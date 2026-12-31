// Darwin equivalents of the Linux descriptor and signal operations.
#include <crt_externs.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#define environ (*_NSGetEnviron())
#define DIRECTORY_ACCESS O_SEARCH
#define TEMP_FAILURE_RETRY(call) __extension__ ({ \
    int rc_; do { rc_ = (call); } while (rc_ == -1 && errno == EINTR); rc_; \
})

// Only used for terminal input and a kqueue. Keep the signal-mask swap
// atomic with the wait, including a pure timeout when both fds are absent.
static int wait_readable(struct pollfd *fds, size_t count,
                         const struct timespec *timeout, const sigset_t *mask) {
    fd_set set;
    FD_ZERO(&set);
    int max = -1;
    for (size_t i = 0; i < count; i++) {
        int fd = fds[i].fd;
        fds[i].revents = 0;
        if (fd < 0) continue;
        if (fd >= FD_SETSIZE) { errno = EINVAL; return -1; }
        FD_SET(fd, &set);
        if (fd > max) max = fd;
    }
    int ready = pselect(max + 1, &set, NULL, NULL, timeout, mask);
    if (ready > 0) {
        for (size_t i = 0; i < count; i++)
            if (fds[i].fd >= 0 && FD_ISSET(fds[i].fd, &set)) fds[i].revents = POLLIN;
    }
    return ready;
}

static int pipe2(int fds[2], int flags) {
    if (flags != O_CLOEXEC || pipe(fds)) return -1;
    if (!fcntl(fds[0], F_SETFD, FD_CLOEXEC) && !fcntl(fds[1], F_SETFD, FD_CLOEXEC)) return 0;
    close(fds[0]);
    close(fds[1]);
    fds[0] = fds[1] = -1;
    return -1;
}

// No process can consume a snapshot until launch. Use a bounded socket
// buffer and refuse a short write instead of blocking or spilling to disk.
static int snapshot_input(const char *source) {
    int fds[2], capacity = 131072;
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, fds)) return -1;
    size_t len = strlen(source);
    int ok = !fcntl(fds[0], F_SETFD, FD_CLOEXEC) &&
             !setsockopt(fds[1], SOL_SOCKET, SO_SNDBUF, &capacity, sizeof(capacity)) &&
             send(fds[1], source, len, MSG_DONTWAIT) == (ssize_t)len;
    close(fds[1]);
    if (ok) return fds[0];
    close(fds[0]);
    return -1;
}

// Darwin's posix_spawnp can interpret an executable text file without
// a shebang as a shell script. Resolve PATH with posix_spawn so a literal
// argv launch never falls back to evaluating shell source.
static int spawn_command(pid_t *pid, const char *program, const posix_spawn_file_actions_t *actions,
                         const posix_spawnattr_t *attr, char **argv, char **env) {
    if (strchr(program, '/')) return posix_spawn(pid, program, actions, attr, argv, env);
    const char *path = getenv("PATH");
    if (!path) path = "/usr/bin:/bin";
    int denied = 0;
    for (;;) {
        const char *end = strchr(path, ':');
        size_t len = end ? (size_t)(end - path) : strlen(path);
        char file[PATH_MAX];
        if (len + strlen(program) + 2 <= sizeof(file)) {
            if (len) snprintf(file, sizeof(file), "%.*s/%s", (int)len, path, program);
            else strcpy(file, program);
            int rc = posix_spawn(pid, file, actions, attr, argv, env);
            if (rc == EACCES) denied = 1;
            else if (rc != ENOENT && rc != ENOTDIR) return rc;
        }
        if (!end) return denied ? EACCES : ENOENT;
        path = end + 1;
    }
}
