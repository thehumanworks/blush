// Only this small relay stays on the host. No terminal or caller-owned file
// descriptors cross into the box, including when output is redirected.
#define _GNU_SOURCE
#include <err.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <unistd.h>

static void disconnect(struct pollfd *source, struct pollfd *sink) {
    // Preserve normal pipeline semantics (e.g. yes | head) on this stream.
    if (source->fd >= 0) close(source->fd);
    source->fd = sink->fd = -1;
}

int main(int argc, char **argv) {
    if (argc < 2) return 125;
    signal(SIGPIPE, SIG_DFL);
    int pipes[2][2];
    // Even with events=0, poll reports a lost reader on a quiet pipe.
    struct pollfd streams[4] = {[2].fd = STDOUT_FILENO, [3].fd = STDERR_FILENO};
    struct pollfd *sinks = streams + 2;
    for (int i = 0; i < 2; i++) {
        if (pipe2(pipes[i], O_CLOEXEC)) err(125, "pipe");
        streams[i] = (struct pollfd){.fd = pipes[i][0], .events = POLLIN};
    }
    pid_t parent = getpid(), child = fork();
    if (child < 0) err(125, "fork");
    if (!child) {
        if (prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent) _exit(125);
        if (dup2(pipes[0][1], 1) < 0 || dup2(pipes[1][1], 2) < 0) err(125, "dup2");
        execv(argv[1], argv + 1);
        err(125, "bubblewrap");
    }
    signal(SIGPIPE, SIG_IGN);  // The reader can disappear between poll and write.
    close(pipes[0][1]);
    close(pipes[1][1]);
    while (streams[0].fd >= 0 || streams[1].fd >= 0) {
        if (poll(streams, 4, -1) < 0) err(125, "poll");
        for (int i = 0; i < 2; i++) {
            if (sinks[i].revents & (POLLERR | POLLHUP | POLLNVAL))
                disconnect(&streams[i], &sinks[i]);
            if (streams[i].fd < 0 || !streams[i].revents) continue;
            char buf[16384];
            ssize_t n = read(streams[i].fd, buf, sizeof buf);
            if (n < 0) err(125, "read");
            if (!n) {
                close(streams[i].fd);
                streams[i].fd = -1;
            }
            for (ssize_t sent = 0; sent < n;) {
                ssize_t written = write(sinks[i].fd, buf + sent, n - sent);
                if (written < 0 && errno == EPIPE) {
                    disconnect(&streams[i], &sinks[i]);
                    break;
                }
                if (written <= 0) err(125, "write");
                sent += written;
            }
        }
    }
    int detached = sinks[0].fd < 0 && sinks[1].fd < 0;
    if (detached) kill(child, SIGKILL);
    int status;
    if (waitpid(child, &status, 0) < 0) err(125, "waitpid");
    if (detached) return 128 + SIGPIPE;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}
