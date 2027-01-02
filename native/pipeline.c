// Unix boundary for Blood's runner. The shell owns parsing, jobs, retention
// policy and outcomes. This file owns only descriptors, process groups and wait.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>
#ifdef __APPLE__
#include <dirent.h>
#include "macos.h"
#define spawn_command literal_command
#include "pipe_writer.h"
#else
#include <linux/magic.h>
#include <sys/inotify.h>
#include <sys/statfs.h>
#define DIRECTORY_ACCESS O_PATH
#define wait_readable ppoll
#define spawn_command posix_spawnp
static int blush_pipe(int fds[2]) { return pipe2(fds, O_CLOEXEC); }
#endif

#include "launch.h"

enum { NORMAL, DEADLINE, CANCELLED, LAUNCH, IO_ERROR, INTERRUPTED, INPUT_ERROR, OUTPUT_ERROR,
       DIRECTORY_REPLACED, DIRECTORY_UNAVAILABLE };
enum { WRONG_DIRECTORY = -4097, NO_DIRECTORY = -4098 };
enum { ECHO_OUTPUT = 1, INHERIT_STDIN = 2, FOREGROUND = 4, INLINE_INPUT = 8, MAX_STAGES = 32 };
static volatile sig_atomic_t interrupted;
static void interrupt(int signal_number) { interrupted = signal_number; }

// At the prompt raw mode handles Ctrl-C as a key. During a shell builtin
// (including wait) interrupt only that operation. The runner temporarily
// replaces this handler and hands the foreground terminal to the pipeline.
static volatile sig_atomic_t waiting_interrupt;
static volatile sig_atomic_t resized;
static int in_prompt;
static void stop_waiting(int sig) { waiting_interrupt = sig; }
static void resize_prompt(int sig) { resized = sig; }
int32_t blush_interactive(void) {
    struct sigaction act = {.sa_handler = stop_waiting};
    sigemptyset(&act.sa_mask);
    if (sigaction(SIGINT, &act, NULL)) return -1;
    act.sa_handler = resize_prompt;
    act.sa_flags = SA_RESTART;
    if (sigaction(SIGWINCH, &act, NULL)) return -1;
    in_prompt = 1;
    return 0;
}
int32_t blush_interrupted(void) {
    int signal_number = waiting_interrupt;
    if (signal_number) waiting_interrupt = 0;
    return signal_number;
}

// Only for a top-level 'script -' after full preflight. EOF alone is not
// enough: a child could rewind a regular file or read a later append.
int32_t blush_end_script_input(void) {
    int fd = TEMP_FAILURE_RETRY(open("/dev/null", O_RDONLY | O_CLOEXEC));
    if (fd < 0) return -1;
    if (fd == STDIN_FILENO) return 0;
    int rc = TEMP_FAILURE_RETRY(dup2(fd, STDIN_FILENO));
    close(fd);
    return rc;
}

// Check without consuming bytes or changing shared descriptor flags. The
// worker uses /dev/null even on success, so a later write cannot feed a job.
int32_t blush_keyed_stdin_ok(void) {
    struct stat st;
    if (fstat(STDIN_FILENO, &st)) return 0;
    if (S_ISCHR(st.st_mode)) {
        struct stat null;
        return isatty(STDIN_FILENO) ||
               (!stat("/dev/null", &null) && st.st_rdev == null.st_rdev);
    }
    if (S_ISREG(st.st_mode)) {
#ifdef __APPLE__
        return lseek(STDIN_FILENO, 0, SEEK_CUR) >= st.st_size;
#else
        // Generated procfs files can contain bytes despite reporting size 0.
        struct statfs fs;
        return !fstatfs(STDIN_FILENO, &fs) && fs.f_type != PROC_SUPER_MAGIC &&
               lseek(STDIN_FILENO, 0, SEEK_CUR) >= st.st_size;
#endif
    }
    if (!S_ISFIFO(st.st_mode)) return 0;
    // Allow a caller closing an empty pipe just after exec a bounded grace
    // period. POLLIN (even with POLLHUP) means there are still queued bytes.
    struct pollfd input = {STDIN_FILENO, POLLIN, 0};
    if (poll(&input, 1, 50) != 1 || !(input.revents & POLLHUP)) return 0;
#ifdef __APPLE__
    // Darwin can return POLLIN and POLLHUP on an empty, closed pipe.
    int remaining;
    return !ioctl(STDIN_FILENO, FIONREAD, &remaining) && !remaining;
#else
    return input.revents == POLLHUP;
#endif
}

static uint64_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

// A suspended terminal program is local to this prompt. A child killed
// externally can also turn up among the detached supervisors we reap here.
static pid_t suspended;
// termios belongs to the terminal. O_NONBLOCK and other file status flags
// belong to open file descriptions, which a spawned child shares with us.
struct terminal_state { struct termios modes; int flags[3]; };
static struct terminal_state suspended_modes;
static int save_terminal(struct terminal_state *state) {
    for (int fd = 0; fd < 3; fd++) {
        state->flags[fd] = TEMP_FAILURE_RETRY(fcntl(fd, F_GETFL));
        if (state->flags[fd] == -1) return -1;
    }
    return TEMP_FAILURE_RETRY(tcgetattr(0, &state->modes));
}

static int restore_terminal_state(const struct terminal_state *state) {
    int rc = TEMP_FAILURE_RETRY(tcsetattr(0, TCSANOW, &state->modes));
    for (int fd = 0; fd < 3; fd++) {
        if (TEMP_FAILURE_RETRY(fcntl(fd, F_SETFL, state->flags[fd])) == -1) rc = -1;
    }
    return rc;
}

void blush_reap(void) {
    pid_t pid;
    while ((pid = TEMP_FAILURE_RETRY(waitpid(-1, NULL, WNOHANG))) > 0)
        if (pid == suspended) suspended = 0;
}

int32_t blush_stopped(void) {
    if (suspended && TEMP_FAILURE_RETRY(waitpid(suspended, NULL, WNOHANG)) != 0)
        suspended = 0;
    return suspended != 0;
}

void blush_hangup(void) {
    if (!blush_stopped()) return;
    kill(-suspended, SIGHUP);
    kill(-suspended, SIGCONT); // Allow a stopped process to handle SIGHUP.
    suspended = 0;
}

static int stop_reason(int root, uint64_t started, uint64_t timeout_ms) {
    if (interrupted) return INTERRUPTED;
    if (timeout_ms && now_ms() - started >= timeout_ms) return DEADLINE;
    if (root >= 0 && !faccessat(root, "cancel", F_OK, 0)) return CANCELLED;
    return NORMAL;
}

static int write_all(int fd, const char *buf, size_t len) {
    while (len) {
        ssize_t n = write(fd, buf, len);
        if (n < 0 && errno == EINTR && !interrupted) continue;
        if (n <= 0) return -1;
        buf += n;
        len -= (size_t)n;
    }
    return 0;
}

static void drop(int *fd) {
    if (*fd >= 0) close(*fd);
    *fd = -1;
}

enum { INPUT_READY = 1, STORE_CHANGED = 2, RESIZED = 4, WATCH_LOST = 8 };

// A prompt and a builtin can have independent readers on the main thread.
// Pin the number and order of roles, including the store at index zero.
enum { MAX_WATCH_DIRS = 1 + 20 };
struct watch {
    struct watch *next;
    int fd;
    size_t count;
    int32_t ids[MAX_WATCH_DIRS];
    int32_t streams[MAX_WATCH_DIRS]; // out = 1, err = 2, both = 3
#ifdef __APPLE__
    DIR *dirs[MAX_WATCH_DIRS];
    struct watch_file *files;
#else
    struct { dev_t device; ino_t inode; } dirs[MAX_WATCH_DIRS];
#endif
};

static struct watch **watch_slot(int fd) {
    static struct watch *readers;
    struct watch **slot = &readers;
    while (*slot && (*slot)->fd != fd) slot = &(*slot)->next;
    return slot;
}

#ifdef __APPLE__
#include "macos_watch.h"
#else
// Even readers open the WAL for writing, so IN_CLOSE_WRITE would make
// each refresh trigger another one. Re-adding an inode returns its old ID.
static int arm_watch(struct watch *w, const char **paths, int initial) {
    if (initial) {
        w->fd = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
        if (w->fd < 0) return -1;
    }
    for (size_t i = 0; i < w->count; i++) {
        if (initial) {
            struct stat st;
            if (stat(paths[i], &st)) return -1;
            w->dirs[i].device = st.st_dev;
            w->dirs[i].inode = st.st_ino;
        }
        int id = inotify_add_watch(w->fd, paths[i], IN_ONLYDIR | IN_MODIFY | IN_MOVE_SELF);
        if (id < 0 || (!initial && id != w->ids[i])) return -1;
        for (size_t j = 0; j < i; j++)
            if (w->ids[j] == id) return -1;
        w->ids[i] = id;
    }
    // A directory can move while the remaining roles are being armed.
    // Validate the paths together before the caller reads leases or bytes.
    for (size_t i = 0; i < w->count; i++) {
        struct stat st;
        if (stat(paths[i], &st) || w->dirs[i].device != st.st_dev ||
            w->dirs[i].inode != st.st_ino) return -1;
    }
    return 0;
}

// A single read coalesces bursts without starving input under continuous
// writes. An overflow may hide a move or a lost watch. In that case
// the descriptor can no longer be trusted to follow the store path.
static int watch_events(int fd) {
    struct watch *w = *watch_slot(fd);
    if (!w) return WATCH_LOST;
    _Alignas(struct inotify_event) char events[4096];
    ssize_t n = TEMP_FAILURE_RETRY(read(fd, events, sizeof(events)));
    if (n < 0 && errno == EAGAIN) return 0;
    if (n <= 0) return WATCH_LOST;
    int result = 0;
    for (ssize_t i = 0; i < n;) {
        struct inotify_event *event = (struct inotify_event *)(events + i);
        if (event->mask & (IN_IGNORED | IN_MOVE_SELF | IN_Q_OVERFLOW)) return WATCH_LOST;
        // The other stream can be noisy. Skip its events without reopening
        // the database, but always honor store writes and identity changes.
        int channel = !event->len ? 0 : !strcmp(event->name, "out") ? 1 :
                      !strcmp(event->name, "err") ? 2 : 0;
        if (!channel || event->wd == w->ids[0]) result |= STORE_CHANGED;
        else {
            for (size_t j = 1; j < w->count; j++)
                if (event->wd == w->ids[j] && (w->streams[j] & channel)) result |= STORE_CHANGED;
        }
        i += sizeof(*event) + event->len;
    }
    return result;
}
#endif

static void close_watch(struct watch *w) {
    drop(&w->fd);
#ifdef __APPLE__
    clear_files(w);
    for (size_t i = 0; i < w->count; i++)
        if (w->dirs[i]) closedir(w->dirs[i]);
#endif
    free(w);
}

void blush_unwatch(int32_t fd) {
    struct watch **slot = watch_slot(fd);
    if (!*slot) return;
    struct watch *w = *slot;
    *slot = w->next;
    close_watch(w);
}

// The job slice packs one NUL-terminated absolute path per additional
// role. Store-only readers retain their original two slots (store, -1).
int32_t blush_watch(const uint8_t *store, size_t len, int32_t existing,
                    const uint8_t *job, size_t job_len, int32_t *ids, size_t count,
                    const int32_t *streams, size_t masks) {
    if (!ids || count < 2 || count > MAX_WATCH_DIRS || !store || !len || len > PATH_MAX ||
        store[0] != '/' || memchr(store, 0, len) != store + len - 1 ||
        (job_len && !job) || job_len > (count - 1) * PATH_MAX || (!job_len && count != 2)) return -1;
    const char *paths[MAX_WATCH_DIRS] = {(const char *)store};
    size_t roles = job_len ? count : 1;
    if (masks != roles - 1 || (masks && !streams)) return -1;
    for (size_t i = 1; i < roles; i++) {
        if (streams[i - 1] < 1 || streams[i - 1] > 3) return -1;
        const uint8_t *end = memchr(job, 0, job_len);
        if (!end || *job != '/' || end - job >= PATH_MAX) return -1;
        paths[i] = (const char *)job;
        job_len -= end - job + 1;
        job = end + 1;
    }
    if (job_len) return -1;

    struct watch **slot = watch_slot(existing);
    if (existing >= 0) {
        // A failed recheck leaves ownership with the caller.
        struct watch *w = *slot;
        if (!w || w->count != roles || memcmp(w->ids, ids, count * sizeof(*ids)) ||
            (masks && memcmp(w->streams + 1, streams, masks * sizeof(*streams))) ||
            arm_watch(w, paths, 0)) return -1;
        return existing;
    }
    struct watch *w = calloc(1, sizeof(*w));
    if (!w) return -1;
    w->count = roles;
    w->ids[1] = -1;
    if (masks) memcpy(w->streams + 1, streams, masks * sizeof(*streams));
    if (arm_watch(w, paths, 1)) {
        close_watch(w);
        return -1;
    }
    memcpy(ids, w->ids, count * sizeof(*ids));
    *slot = w;
    return w->fd;
}

// A single paste can span multiple tty reads. A queued return is still
// part of the burst, even if it follows the end marker in a later read.
int32_t blush_input_queued(void) {
    struct pollfd input = {STDIN_FILENO, POLLIN, 0};
    int n = TEMP_FAILURE_RETRY(poll(&input, 1, 0));
    if (n < 0 || (input.revents & (POLLERR | POLLHUP | POLLNVAL))) return -1;
    return n;
}

// Wait for a committed-work hint, never terminal input. Block SIGINT
// across the flag check and let ppoll unmask it atomically for a prompt
// builtin. Blood owns the absolute budget and rechecks state after a wake.
int32_t blush_change_wait(int32_t fd, int32_t other, uint64_t ms) {
    struct pollfd watches[] = {{fd, POLLIN, 0}, {other, POLLIN, 0}};
    size_t count = other >= 0 ? 2 : 1;
    if (ms > INT32_MAX) ms = INT32_MAX;
    struct timespec delay = {.tv_sec = ms / 1000, .tv_nsec = (ms % 1000) * 1000000};
    sigset_t block, prior;
    sigemptyset(&block);
    sigaddset(&block, SIGINT);
    if (sigprocmask(SIG_BLOCK, &block, &prior)) return -1;
    int n = waiting_interrupt ? 0 : wait_readable(watches, count, &delay, &prior);
    if (n < 0 && errno == EINTR) n = 0;
    if (sigprocmask(SIG_SETMASK, &prior, NULL)) return -1;
    if (n <= 0) return n;
    int changed = 0;
    for (size_t i = 0; i < count; i++) {
        if (watches[i].revents & (POLLERR | POLLHUP | POLLNVAL)) return -1;
        if (!(watches[i].revents & POLLIN)) continue;
        int event = watch_events(watches[i].fd);
        if (event & WATCH_LOST) return -1;
        if (event) changed |= 1 << i;
    }
    return changed ? changed : 4; // Only unrequested streams changed.
}

// Block both signals between testing their flags and sleeping. Return zero
// on SIGINT so the editor can cancel, retaining any open paste frame.
int32_t blush_prompt_wait(int32_t fd, int32_t retry) {
    struct pollfd fds[] = {{STDIN_FILENO, POLLIN, 0}, {fd, POLLIN, 0}};
    const struct timespec delay = {.tv_nsec = 50000000}, zero = {0};
    sigset_t block, prior;
    sigemptyset(&block);
    sigaddset(&block, SIGWINCH);
    sigaddset(&block, SIGINT);
    if (sigprocmask(SIG_BLOCK, &block, &prior)) return -1;
    sigset_t waiting = prior;
    sigdelset(&waiting, SIGWINCH);
    sigdelset(&waiting, SIGINT);
    int result = 0;
    while (!result && !waiting_interrupt) {
        int n = wait_readable(fds, 2, resized ? &zero : retry ? &delay : NULL, resized ? NULL : &waiting);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) { result = -1; break; }
        if (fds[0].revents & (POLLIN | POLLHUP)) result |= INPUT_READY;
        else if (fds[0].revents) { result = -1; break; }
        if (resized) { resized = 0; result |= RESIZED; }
        else if (!n) result |= STORE_CHANGED;
        if (fds[1].revents & (POLLERR | POLLHUP | POLLNVAL)) result |= WATCH_LOST;
        else if (fds[1].revents & POLLIN) result |= watch_events(fd);
    }
    if (sigprocmask(SIG_SETMASK, &prior, NULL)) return -1;
    return result;
}

// Keep one pending chunk per stream. A slow reader only applies backpressure
// to its own stream, and the supervisor still polls for cancellation.
enum echo_kind { ECHO_FD, ECHO_SOCKET, ECHO_PIPE, ECHO_DIRECT };
struct stream {
    int echo;
    enum echo_kind kind;
    size_t offset, pending;
    char data[32768];
    char *tail;
#ifdef __APPLE__
    struct pipe_writer writer;
#endif
};

enum { TAIL_LIMIT = 65536, STAGE_TAIL_LIMIT = 16384 };

static int create_capture(int root, const char *name) {
    return openat(root, name, O_CREAT | O_EXCL | O_NOFOLLOW | O_WRONLY | O_CLOEXEC, 0600);
}

// Reject non-regular files before opening. Linux pins the inode through
// the open. Darwin checks for a replacement before using the descriptor.
static int open_regular(int base, const char *path, int flags, struct stat *st) {
    if (flags & O_CREAT) {
        int fd = openat(base, path, flags | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
        if (fd >= 0) {
            if (fstat(fd, st) || !S_ISREG(st->st_mode)) drop(&fd);
            return fd;
        }
        if (errno != EEXIST) return -1;
    }
#ifdef __APPLE__
    // Darwin has no O_PATH. Check both sides of the open and never
    // truncate, read or write until the identities and types agree.
    struct stat prior;
    if (fstatat(base, path, &prior, AT_SYMLINK_NOFOLLOW) || !S_ISREG(prior.st_mode)) return -1;
    int fd = openat(base, path, (flags & ~O_CREAT) | O_NONBLOCK | O_NOFOLLOW | O_NOCTTY | O_CLOEXEC);
    if (fd >= 0 && (fstat(fd, st) || !S_ISREG(st->st_mode) ||
                    prior.st_dev != st->st_dev || prior.st_ino != st->st_ino)) drop(&fd);
#else
    int pin = openat(base, path, O_PATH | O_NOFOLLOW | O_CLOEXEC);
    if (pin < 0) return -1;
    int fd = -1;
    if (!fstat(pin, st) && S_ISREG(st->st_mode)) {
        char name[48];
        snprintf(name, sizeof(name), "/proc/self/fd/%d", pin);
        fd = open(name, (flags & ~O_CREAT) | O_CLOEXEC);
    }
    drop(&pin);
#endif
    return fd;
}

// Check the open descriptors, including hard links, before truncating anything.
static int conflicts(int fd, const struct stat *file) {
    struct stat st;
    return fd >= 0 && (fstat(fd, &st) ||
                       (st.st_dev == file->st_dev && st.st_ino == file->st_ino));
}

static int append_tail(char **tail, size_t capacity, uint64_t total,
                       const char *data, size_t count) {
    if (!*tail) {
        *tail = malloc(capacity);
        if (!*tail) return -1;
    }
    while (count) {
        size_t pos = total % capacity;
        size_t n = capacity - pos;
        if (n > count) n = count;
        memcpy(*tail + pos, data, n);
        total += n;
        data += n;
        count -= n;
    }
    return 0;
}

// Keep live offsets stable. Only bytes beyond the prefix enter the ring.
static int capture(struct stream *s, int fd, size_t count, uint64_t total, uint64_t limit) {
    uint64_t room = total < limit ? limit - total : 0;
    size_t at = room < count ? room : count;
    if (at && write_all(fd, s->data, at)) return -1;
    if (at == count) return 0;
    return append_tail(&s->tail, TAIL_LIMIT, total + at - limit, s->data + at, count - at);
}

// Concatenate the rings without padding. Each length is min(total, capacity).
static int save_tails(int root, const char *name, char *const *tails,
                      const uint64_t *totals, size_t count, size_t capacity) {
    int fd = create_capture(root, name);
    if (fd < 0) return -1;
    int failed = 0;
    for (size_t i = 0; i < count && !failed; ++i) {
        if (!totals[i]) continue;
        // After wraparound the next write position holds the oldest byte.
        size_t len = totals[i] < capacity ? totals[i] : capacity;
        size_t pos = totals[i] > capacity ? totals[i] % capacity : 0;
        failed = !tails[i] || write_all(fd, tails[i] + pos, len - pos) ||
                 write_all(fd, tails[i], pos);
    }
    if (!failed && fsync(fd)) failed = 1;
    if (close(fd) || failed) {
        unlinkat(root, name, 0);
        return -1;
    }
    return 0;
}

static int echo_fd(int fd, enum echo_kind *kind) {
    struct stat st;
    if (fstat(fd, &st)) return -1;
    *kind = S_ISSOCK(st.st_mode) ? ECHO_SOCKET : ECHO_FD;
    // A dup shares O_NONBLOCK with the caller. Reopen pipes and terminals
    // independently. Keep the original offset for redirected regular files.
#ifdef __APPLE__
    if (isatty(fd)) {
        char path[PATH_MAX];
        if (ttyname_r(fd, path, sizeof(path))) return -1;
        return open(path, O_WRONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
    }
    if (S_ISFIFO(st.st_mode)) *kind = ECHO_PIPE;
    struct stat null;
    if (S_ISREG(st.st_mode) || (S_ISCHR(st.st_mode) && !stat("/dev/null", &null) &&
                              st.st_rdev == null.st_rdev)) *kind = ECHO_DIRECT;
#else
    if (S_ISFIFO(st.st_mode) || isatty(fd))
        return open(fd == 1 ? "/proc/self/fd/1" : "/proc/self/fd/2",
                    O_WRONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
#endif
    return fcntl(fd, F_DUPFD_CLOEXEC, 3);
}

static int flush_echo(struct stream *s) {
#ifdef __APPLE__
    if (s->kind == ECHO_PIPE) {
        if (finish_pipe_write(&s->writer)) return -1;
        s->pending = 0;
        return 0;
    }
#endif
    const char *p = s->data + s->offset;
    ssize_t n = s->kind == ECHO_SOCKET ? send(s->echo, p, s->pending, MSG_DONTWAIT)
                                       : write(s->echo, p, s->pending);
    if (n < 0 && (errno == EINTR || errno == EAGAIN)) return 0;
    if (n <= 0) return -1;
    s->offset += n;
    s->pending -= n;
    return 0;
}

// The command is never a shell string. Each word, including an empty one,
// has its own NUL terminator and the child gets exactly argc words.
static char *word(const uint8_t **p, const uint8_t *end) {
    const uint8_t *start = *p;
    const uint8_t *stop = memchr(start, 0, (size_t)(end - start));
    if (!stop) return NULL;
    *p = stop + 1;
    return (char *)start;
}

static int same_directory(const struct stat *a, const struct stat *b) {
    return a->st_dev == b->st_dev && a->st_ino == b->st_ino;
}

#include "session.h"
#include "mcp.h"
#include "mcp_alias.h"

// Where the filesystem reports creation time, distinguish a deleted
// working directory from one created later with the same inode number.
// Directory edits change ctime and mtime, so neither is a safe substitute.
uint64_t blush_directory_birth(const uint8_t *path, size_t len) {
    if (!len || memchr(path, 0, len) != path + len - 1) return 0;
#ifdef __APPLE__
    struct stat st;
    if (stat((const char *)path, &st)) return 0;
    return (uint64_t)st.st_birthtimespec.tv_sec * 1000000000 + st.st_birthtimespec.tv_nsec;
#else
    struct statx st;
    if (statx(AT_FDCWD, (const char *)path, 0, STATX_BTIME, &st) || !(st.stx_mask & STATX_BTIME)) return 0;
    return (uint64_t)st.stx_btime.tv_sec * 1000000000 + st.stx_btime.tv_nsec;
#endif
}

// Each shell owns its process cwd. A new worker inherits the same reference
// before acknowledging a submission. Pin the requested target before
// accepting its resolved name. Absolute home aliases can depend on cwd.
int32_t blush_enter(const uint8_t *words, size_t len) {
    if (!words || !len || len > PTRDIFF_MAX) return EINVAL;
    const uint8_t *end = words + len;
    char *path = word(&words, end), *name = word(&words, end);
    if (!path || !*path || !name || *name != '/') return EINVAL;
    char *prior = NULL, *home = NULL;
    if (words != end) {
        prior = word(&words, end);
        home = word(&words, end);
        if (!prior || *prior != '/' || !home || *home != '/' || words != end) return EINVAL;
    }
    int fd = open(path, DIRECTORY_ACCESS | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return errno;
    struct stat actual, named, store;
    int rc = 0, previous = -1;
    if (fstat(fd, &actual) || stat(name, &named)) rc = errno;
    else if (!same_directory(&actual, &named)) rc = ENOENT;
    else if (home && stat(prior, &store)) rc = errno;
    // Rollback is best effort. An unsearchable old cwd must still let
    // the shell enter a known good absolute directory.
    if (!rc && home) previous = open(".", DIRECTORY_ACCESS | O_DIRECTORY | O_CLOEXEC);
    if (!rc && fchdir(fd)) rc = errno;
    else if (!rc && home) {
        if (stat(home, &named) || !same_directory(&store, &named)) rc = ENOENT;
        else if (strcmp(prior, home) && setenv("BLUSH_HOME", home, 1)) rc = errno;
        // Never return to a shell that would open a different job store.
        if (rc && (previous < 0 || fchdir(previous))) _exit(125);
    }
    drop(&previous);
    drop(&fd);
    return rc;
}

// The saved absolute name is evidence, never a way to re-enter a checkout.
// Once checked, all relative redirects and spawns use the inherited cwd.
static int check_directory(const char *cwd) {
    struct stat actual, named;
    if (stat(cwd, &named) || stat(".", &actual)) return errno;
    if (!S_ISDIR(named.st_mode)) return ENOTDIR;
    return same_directory(&actual, &named) ? 0 : WRONG_DIRECTORY;
}

static int launch(pid_t *pid, pid_t group, char **argv,
                  int input, int output, int error, char **env, int terminal, int protect_suspend) {
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attr;
    sigset_t defaults, mask;
    sigemptyset(&mask);
    sigemptyset(&defaults);
    sigaddset(&defaults, SIGPIPE);
    sigaddset(&defaults, SIGINT);
    sigaddset(&defaults, SIGQUIT);
    sigaddset(&defaults, SIGTTOU);
    sigaddset(&defaults, SIGTTIN);
    // For captured foreground work in the native prompt, inherit the
    // supervisor's ignored SIGTSTP. The tty still consumes its configured
    // suspend character instead of delivering it as program input.
    // Attached programs and detached/noninteractive work retain defaults.
    if (!protect_suspend) sigaddset(&defaults, SIGTSTP);
    if (terminal) {
        sigaddset(&defaults, SIGHUP);
        sigaddset(&defaults, SIGTERM);
        sigaddset(&defaults, SIGWINCH);
    }
    int rc = posix_spawn_file_actions_init(&actions);
    if (rc) return rc;
    rc = posix_spawnattr_init(&attr);
    if (rc) { posix_spawn_file_actions_destroy(&actions); return rc; }
    short flags = POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_SETSIGDEF | POSIX_SPAWN_SETSIGMASK;
#ifdef __APPLE__
    flags |= POSIX_SPAWN_CLOEXEC_DEFAULT;
    if (terminal) flags |= POSIX_SPAWN_START_SUSPENDED;
#endif
    if (!rc) rc = posix_spawnattr_setflags(&attr, flags);
    if (!rc) rc = posix_spawnattr_setpgroup(&attr, group);
    if (!rc) rc = posix_spawnattr_setsigdefault(&attr, &defaults);
    if (!rc) rc = posix_spawnattr_setsigmask(&attr, &mask);
    if (!rc) rc = posix_spawn_file_actions_addchdir_np(&actions, ".");
    if (!rc) rc = posix_spawn_file_actions_adddup2(&actions, input, 0);
    if (!rc) rc = posix_spawn_file_actions_adddup2(&actions, output, 1);
    if (!rc) rc = posix_spawn_file_actions_adddup2(&actions, error, 2);
    // Give the program the foreground before its first terminal read.
#ifndef __APPLE__
    if (!rc && terminal) rc = posix_spawn_file_actions_addtcsetpgrp_np(&actions, 0);
    if (!rc) rc = posix_spawn_file_actions_addclosefrom_np(&actions, 3);
#endif
    if (!rc) rc = spawn_command(pid, argv[0], &actions, &attr, argv, env);
    posix_spawnattr_destroy(&attr);
    posix_spawn_file_actions_destroy(&actions);
    return rc;
}

// Publish only the run number and physical identity of the opened capture
// directory. Private and interactive wrappers preserve the outer marker.
enum { WORKER_SIZE = sizeof("BLUSH_WORKER=") + 3 * 20 + 2 };
static void worker_marker(char *marker, const char *dir, int root) {
    const char *leaf = strrchr(dir, '/');
    struct stat st;
    if (!leaf || strncmp(leaf, "/run-", 5) || fstat(root, &st)) return;
    const char *id = leaf + 5;
    size_t len = strspn(id, "0123456789");
    if (!len || len > 20 || id[len]) return;
#ifdef __APPLE__
    // Blood reads Darwin's signed dev_t as an unsigned 32-bit word.
    uint32_t dev = (uint32_t)st.st_dev;
#else
    dev_t dev = st.st_dev;
#endif
    snprintf(marker, WORKER_SIZE, "BLUSH_WORKER=%s:%llu:%llu", id,
             (unsigned long long)dev, (unsigned long long)st.st_ino);
}

// Replace every duplicate in the child's vector, never the supervisor's.
static char **child_environment(const char *cwd, char **pwd, char *worker) {
    size_t envc = 0;
    while (environ[envc]) envc++;
    char **env = calloc(envc + 3, sizeof(*env));
    *pwd = malloc(strlen(cwd) + 5);
    if (!env || !*pwd) { free(*pwd); free(env); return NULL; }
    strcpy(*pwd, "PWD=");
    strcat(*pwd, cwd);
    size_t at = 0;
    for (size_t i = 0; i < envc; i++) {
        if (!strncmp(environ[i], "PWD=", 4)) continue;
        if (worker && !strncmp(environ[i], "BLUSH_WORKER=", 13)) continue;
        env[at++] = environ[i];
    }
    if (worker) env[at++] = worker;
    env[at] = *pwd;
    return env;
}

// Some agents pass all three descriptors of a PTY without making it
// their controlling terminal. An explicitly requested nested shell may
// share those streams without trying to claim foreground ownership.
static int plain_guest_tty(void) {
    struct stat first, current;
    if (fstat(0, &first)) return 0;
    for (int fd = 0; fd < 3; ++fd) {
        if (!isatty(fd) || fstat(fd, &current) ||
            current.st_rdev != first.st_rdev || current.st_dev != first.st_dev ||
            current.st_ino != first.st_ino ||
            TEMP_FAILURE_RETRY(tcgetpgrp(fd)) != -1 || errno != ENOTTY) return 0;
    }
    return 1;
}

// A NULL argv resumes the prompt's suspended group. No stream is intercepted.
// The leader remains our waitable child until it exits or we give up on it.
static int32_t foreground(const char *cwd, char **argv, char **env, int guest) {
    pid_t shell = getpgrp(), pid = suspended;
    int controlled = !(guest && argv && plain_guest_tty());
    if (controlled) {
        for (int fd = 0; fd < 3; ++fd)
            if (TEMP_FAILURE_RETRY(tcgetpgrp(fd)) != shell) return -ENOTTY;
    }
    struct terminal_state modes;
    if (save_terminal(&modes)) return -4096;

    // Reclaiming the terminal from the background must not stop the shell.
    // An inherited ignored SIGCHLD would make the child unwaitable.
    const int signals[] = {SIGTTOU, SIGTSTP, SIGINT, SIGQUIT, SIGCHLD};
    enum { N_SIGNALS = sizeof(signals) / sizeof(signals[0]) };
    struct sigaction prior[N_SIGNALS], act = {0};
    int installed = 0, result = -4096, status;
    sigemptyset(&act.sa_mask);
    for (; installed < N_SIGNALS; ++installed) {
        act.sa_handler = signals[installed] == SIGCHLD ? SIG_DFL : SIG_IGN;
        if (sigaction(signals[installed], &act, &prior[installed])) goto restore_signals;
    }
    if (argv) {
        int rc = check_directory(cwd);
        if (rc) { result = rc == WRONG_DIRECTORY ? WRONG_DIRECTORY : NO_DIRECTORY; goto restore_terminal; }
        rc = launch(&pid, 0, argv, 0, 1, 2, env, controlled, 0);
        // exec can fail after the spawn action has transferred the terminal.
        if (rc) { result = -rc; goto restore_terminal; }
#ifdef __APPLE__
        if (controlled && (TEMP_FAILURE_RETRY(tcsetpgrp(0, pid)) || kill(pid, SIGCONT))) {
            kill(pid, SIGKILL);
            TEMP_FAILURE_RETRY(waitpid(pid, NULL, 0));
            goto restore_terminal;
        }
#endif
    } else {
        if (TEMP_FAILURE_RETRY(tcsetpgrp(0, pid)) ||
            restore_terminal_state(&suspended_modes) ||
            kill(-pid, SIGCONT)) goto restore_terminal;
        suspended = 0;
    }
    if (TEMP_FAILURE_RETRY(waitpid(pid, &status, WUNTRACED)) < 0) goto restore_terminal;
    if (WIFSTOPPED(status)) {
        if (!controlled || save_terminal(&suspended_modes)) {
            kill(-pid, SIGKILL);
            TEMP_FAILURE_RETRY(waitpid(pid, NULL, 0));
        } else {
            suspended = pid;
            result = 512 + WSTOPSIG(status);
        }
    } else {
        result = WIFSIGNALED(status) ? 256 + WTERMSIG(status) : WEXITSTATUS(status);
    }
restore_terminal:
    if (controlled && TEMP_FAILURE_RETRY(tcsetpgrp(0, shell))) result = -4096;
    if (restore_terminal_state(&modes)) result = -4096;
restore_signals:
    for (int i = 0; i < installed; ++i) sigaction(signals[i], &prior[i], NULL);
    return result;
}

int32_t blush_fg(void) {
    if (!blush_stopped()) return -ECHILD;
    return foreground(NULL, NULL, NULL, 0);
}

// Packed fields: absolute cwd followed by exactly argc NUL-terminated words.
// Result is exit, 256+signal, 512+stop signal, -errno, a directory sentinel,
// or -4096 on internal error.
int32_t blush_interact(const uint8_t *words, size_t len, uint64_t argc, int32_t guest) {
    if (blush_stopped()) return -EBUSY;
    if (!words || !len || len > PTRDIFF_MAX || !argc || argc > 65536) return -4096;
    const uint8_t *end = words + len;
    char *cwd = word(&words, end);
    if (!cwd || *cwd != '/' || argc > (size_t)(end - words)) return -4096;
    char **argv = calloc(argc + 1, sizeof(*argv));
    if (!argv) return -4096;
    for (size_t i = 0; i < argc; ++i) {
        if (!(argv[i] = word(&words, end))) { free(argv); return -4096; }
    }
    if (words != end) { free(argv); return -4096; }
    char *pwd;
    char **env = child_environment(cwd, &pwd, NULL);
    if (!env) { free(argv); return -4096; }
    int32_t result = foreground(cwd, argv, env, guest);
    free(pwd);
    free(env);
    free(argv);
    return result;
}

// Packed fields: absolute cwd, saved path or inline JSON, capture directory, input file,
// output file, output mode, then argv vectors. Empty optional fields mean none.
// Per-stage status is exit, 256+signal, -errno, or -4096 for an unlaunched
// stage. Totals are final stdout, combined stderr, then each stage's stderr.
// Only the supervisor's main thread enters this call.
int32_t blush_pipeline(const uint8_t *words, size_t len,
                       const uint64_t *sizes, size_t count,
                       int32_t *codes, size_t n_codes, uint64_t *total, size_t n_total,
                       uint64_t timeout_ms, uint64_t limit, uint32_t flags) {
    if (!words || !sizes || !codes || !total || !len || len > PTRDIFF_MAX ||
        !count || count > MAX_STAGES || n_codes != count || n_total != 2 + count ||
        (flags & ~(ECHO_OUTPUT | INHERIT_STDIN | FOREGROUND | INLINE_INPUT)))
        return IO_ERROR;
    const uint8_t *end = words + len;
    char *cwd = word(&words, end), *source = word(&words, end), *dir = word(&words, end);
    char *in = word(&words, end), *out = word(&words, end), *mode = word(&words, end);
    if (!cwd || *cwd != '/' || !source || !dir || !in || !out || !mode ||
        (*source && *in) || (!!*out != !!*mode) ||
        (*mode && strcmp(mode, "write") && strcmp(mode, "append"))) return IO_ERROR;
    if ((flags & INLINE_INPUT) && (!(flags & FOREGROUND) || (flags & INHERIT_STDIN) ||
                                  !*source || strlen(source) > 65536)) return INPUT_ERROR;
    // Validate the entire request before creating files or starting any stage.
    size_t argc = 0;
    for (size_t i = 0; i < count; ++i) {
        if (!sizes[i] || sizes[i] > 65536) return IO_ERROR;
        argc += sizes[i];
    }
    if (argc > (size_t)(end - words)) return IO_ERROR;
    char **args = calloc(argc + count, sizeof(*args));
    if (!args) return IO_ERROR;
    char **argv[MAX_STAGES], **next_arg = args;
    for (size_t i = 0; i < count; ++i) {
        argv[i] = next_arg;
        for (size_t j = 0; j < sizes[i]; ++j) {
            if (!(*next_arg++ = word(&words, end))) { free(args); return IO_ERROR; }
        }
        next_arg++; // calloc supplied the terminating NULL
    }
    if (words != end) { free(args); return IO_ERROR; }

    char *pwd;
    char worker[WORKER_SIZE] = "BLUSH_WORKER=";
    char **env = child_environment(cwd, &pwd, *dir ? worker : NULL);
    if (!env) { free(args); return IO_ERROR; }

    pid_t pids[MAX_STAGES] = {0}, tty_group = -1;
    struct termios tty_modes;
    int stdin_flags = -1;
    struct stream streams[2] = {{.echo = -1}, {.echo = -1}};
    // Pipe zero is final stdout. Pipe i+1 carries stage i's stderr.
    int pipes[MAX_STAGES + 1][2];
    for (size_t i = 0; i <= count; ++i) pipes[i][0] = pipes[i][1] = -1;
    char *stage_tails[MAX_STAGES] = {0};
    memset(total, 0, n_total * sizeof(*total));
    int save[2] = {-1,-1};
    int input = -1, root = -1, base = -1, reason = IO_ERROR;
    uint64_t started = now_ms();
    size_t launched = 0;
    interrupted = 0;
    const int signals[] = {SIGINT, SIGQUIT, SIGPIPE, SIGTTOU, SIGCHLD, SIGTSTP};
    enum { N_SIGNALS = sizeof(signals) / sizeof(signals[0]) };
    struct sigaction prior[N_SIGNALS], act = {0};
    int installed = 0, partial_line = -1;
    sigemptyset(&act.sa_mask);
    for (; installed < N_SIGNALS; ++installed) {
        int sig = signals[installed];
        // An inherited SIG_IGN for SIGCHLD would auto-reap our children.
        act.sa_handler = sig == SIGCHLD ? SIG_DFL :
                         sig == SIGINT || sig == SIGQUIT ? interrupt : SIG_IGN;
        if (sig == SIGTSTP && (!in_prompt || !(flags & FOREGROUND))) {
            // Keep the previous disposition outside an interactive native
            // pipeline. The spawn itself resets SIGTSTP for those children.
            if (sigaction(sig, NULL, &prior[installed])) goto cleanup;
            continue;
        }
        if (sigaction(sig, &act, &prior[installed])) goto cleanup;
    }
    if (flags & ECHO_OUTPUT) {
        for (int i = *out ? 1 : 0; i < 2; ++i) {
            streams[i].echo = echo_fd(i + 1, &streams[i].kind);
            if (streams[i].echo < 0) goto cleanup;
        }
    }
    if (*dir) {
        root = open(dir, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        if (root < 0) goto cleanup;
        worker_marker(worker, dir, root);
        for (int i = 0; i < 2; ++i) {
            save[i] = create_capture(root, i ? "err" : "out");
            if (save[i] < 0) goto cleanup;
        }
    }
    // Ctrl-C can arrive while the job's durable reservation is committing.
    // Transfer it after installing our handler and before a failed redirect
    // could turn it into an ordinary error eligible for a recovery branch.
    if ((flags & FOREGROUND) && blush_interrupted()) interrupted = SIGINT;
    if (interrupted) { reason = INTERRUPTED; goto cleanup; }
    int check = check_directory(cwd);
    if (check == WRONG_DIRECTORY) { reason = DIRECTORY_REPLACED; goto cleanup; }
    if (check) {
        // Preserve the original launch errno unless redirect setup failed
        // before a stage could be attempted.
        if (!*in && !*out) codes[0] = -check;
        reason = DIRECTORY_UNAVAILABLE;
        goto cleanup;
    }
    if (*in || *out) {
        base = open(".", DIRECTORY_ACCESS | O_DIRECTORY | O_CLOEXEC);
        if (base < 0) { reason = *in ? INPUT_ERROR : OUTPUT_ERROR; goto cleanup; }
    }
    struct stat file;
    if (*in) {
        input = open_regular(base, in, O_RDONLY, &file);
        if (input < 0 || conflicts(save[0], &file) || conflicts(save[1], &file)) {
            reason = INPUT_ERROR;
            goto cleanup;
        }
    } else if (flags & INLINE_INPUT) {
        // A pipe could block before the first filter exists. Keep the
        // snapshot out of argv, the environment and the workspace.
#ifdef __APPLE__
        input = snapshot_input(source);
        if (input < 0) {
#else
        input = memfd_create("blush-input", MFD_CLOEXEC);
        if (input < 0 || write_all(input, source, strlen(source)) || lseek(input, 0, SEEK_SET) < 0) {
#endif
            reason = interrupted ? INTERRUPTED : INPUT_ERROR;
            goto cleanup;
        }
    } else if (*source) input = open_regular(AT_FDCWD, source, O_RDONLY, &file);
    else if (flags & INHERIT_STDIN) input = fcntl(0, F_DUPFD_CLOEXEC, 3);
    else input = open("/dev/null", O_RDONLY | O_CLOEXEC);
    if (input < 0 || (!*out && blush_pipe(pipes[0]))) goto cleanup;
    if ((flags & FOREGROUND) && TEMP_FAILURE_RETRY(tcgetpgrp(0)) == getpgrp()) {
        stdin_flags = TEMP_FAILURE_RETRY(fcntl(0, F_GETFL));
        if (stdin_flags == -1 || TEMP_FAILURE_RETRY(tcgetattr(0, &tty_modes))) goto cleanup;
        tty_group = getpgrp();
    }
    if (*out) {
        int stop = stop_reason(root, started, timeout_ms);
        if (stop) { reason = stop; goto cleanup; }
        // O_PATH can pin a directory without search permission. Absolute
        // outputs skip dirfd lookup, so check traversal before creation or
        // truncation. Relative opens already require it.
        if (*out == '/' && fstatat(base, ".", &file, 0)) {
            reason = OUTPUT_ERROR;
            goto cleanup;
        }
        int append = !strcmp(mode, "append");
        // The last stage writes directly to the file. There is no stdout
        // reader to poll, and the job's normal stdout capture stays empty.
        int fd = open_regular(base, out, O_WRONLY | O_CREAT | (append ? O_APPEND : 0), &file);
        pipes[0][1] = fd;
        if (fd < 0 || conflicts(input, &file) || conflicts(save[0], &file) ||
            conflicts(save[1], &file) || (!append && ftruncate(fd, 0))) {
            reason = OUTPUT_ERROR;
            goto cleanup;
        }
    }
    drop(&base);

    for (size_t i = 0; i < count; ++i) {
        int stop = stop_reason(root, started, timeout_ms);
        if (stop) { reason = stop; goto cleanup; }
        int next[2] = {-1,-1};
        int last = i + 1 == count;
        if (blush_pipe(pipes[i+1]) || (!last && blush_pipe(next))) goto cleanup;
        int rc = launch(&pids[i], pids[0], argv[i], input,
                        last ? pipes[0][1] : next[1], pipes[i+1][1], env, 0, in_prompt && tty_group > 0);
        drop(&pipes[i+1][1]);
        drop(&input);
        drop(&next[1]);
        input = next[0];
        if (rc) { codes[i] = -rc; reason = LAUNCH; goto cleanup; }
        launched++;
        if (!i && tty_group > 0) {
            if (TEMP_FAILURE_RETRY(tcsetpgrp(0, pids[0]))) goto cleanup;
            kill(-pids[0], SIGCONT);
        }
    }
    drop(&pipes[0][1]);
    size_t open_streams = count + !*out, next_error = 0;
    while (1) {
        int stop = stop_reason(root, started, timeout_ms);
        if (stop) { reason = stop; break; }
        // Leave children waitable until the whole group is finished. Holding the
        // leader prevents its process group ID being recycled before cleanup.
        size_t exited = 0;
        for (size_t i = 0; i < count; ++i) {
            siginfo_t si = {0};
            if (waitid(P_PID, pids[i], &si, WEXITED | WSTOPPED | WNOHANG | WNOWAIT)) {
                if (errno == EINTR) continue;
                goto cleanup;
            }
            if (si.si_pid && si.si_code == CLD_STOPPED) { reason = INTERRUPTED; goto cleanup; }
            if (si.si_pid) exited++;
        }
        if (!open_streams && exited == count) { reason = NORMAL; break; }
        struct pollfd fds[MAX_STAGES + 3];
        for (int i = 0; i < 2; ++i) {
            struct stream *s = &streams[i];
            fds[i] = (struct pollfd){s->pending ? s->echo : -1, POLLOUT, 0};
#ifdef __APPLE__
            if (s->pending && s->kind == ECHO_PIPE)
                fds[i] = (struct pollfd){s->writer.channel[0], POLLIN, 0};
#endif
        }
        for (size_t i = 0; i <= count; ++i)
            fds[i+2] = (struct pollfd){streams[i != 0].pending ? -1 : pipes[i][0], POLLIN, 0};
        int delay = open_streams ? 25 : 1;
        if (timeout_ms) {
            uint64_t elapsed = now_ms() - started;
            if (elapsed >= timeout_ms) { reason = DEADLINE; break; }
            if (timeout_ms - elapsed < (uint64_t)delay) delay = (int)(timeout_ms - elapsed);
        }
        int ready = poll(fds, count + 3, delay);
        if (ready < 0 && errno != EINTR) goto cleanup;
        if (ready <= 0) continue;
        for (int i = 0; i < 2; ++i) {
            struct stream *s = &streams[i];
            if (fds[i].revents & (POLLERR | POLLHUP | POLLNVAL)) goto cleanup;
            if (fds[i].revents & fds[i].events) {
                size_t before = s->offset;
                if (flush_echo(s)) goto cleanup;
                if (in_prompt && s->offset > before && isatty(s->echo))
                    partial_line = s->data[s->offset - 1] != '\n' ? s->echo : -1;
            }
        }
        // Echo has one shared stderr buffer. Rotate the first candidate so
        // a busy writer cannot monopolize it. Stdout is always independent.
        for (size_t j = 0; j <= count; ++j) {
            size_t src = j ? 1 + (next_error + j - 1) % count : 0;
            if (!fds[src+2].revents) continue;
            int i = src != 0;
            struct stream *s = &streams[i];
            ssize_t n = read(pipes[src][0], s->data, sizeof(s->data));
            if (n < 0 && errno == EINTR) continue;
            if (n < 0) goto cleanup;
            if (!n) { drop(&pipes[src][0]); open_streams--; continue; }
            // Bytes read from the child count even on a partial disk write.
            uint64_t before = total[i];
            total[i] += (uint64_t)n;
            int stage_error = 0;
            if (src) {
                uint64_t prior_bytes = total[src+1];
                total[src+1] += (uint64_t)n;
                if (root >= 0 && count > 1)
                    stage_error = append_tail(&stage_tails[src-1], STAGE_TAIL_LIMIT,
                                              prior_bytes, s->data, n);
            }
            // Keep the combined ring in sync with its byte count even if
            // this stage could not allocate its own tail.
            if (save[i] >= 0 && capture(s, save[i], n, before, limit)) goto cleanup;
            if (stage_error) goto cleanup;
            if (s->echo >= 0) {
                s->offset = 0;
                s->pending = n;
#ifdef __APPLE__
                if (s->kind == ECHO_PIPE && submit_pipe_write(&s->writer, s->echo, s->data, s->pending))
                    goto cleanup;
#endif
                if (s->kind == ECHO_DIRECT && flush_echo(s)) goto cleanup;
                if (src) { next_error = src % count; break; }
            }
        }
    }
cleanup:
    free(pwd);
    free(env);
    free(args);
    if (reason != NORMAL && launched) {
        kill(-pids[0], SIGKILL);
        // A later stage can leave the group via setsid(). These direct PIDs
        // remain reserved until we reap them below.
        for (size_t i = 0; i < launched; ++i) kill(pids[i], SIGKILL);
    }
    drop(&input);
    drop(&base);
    for (size_t i = 0; i <= count; ++i) {
        drop(&pipes[i][0]);
        drop(&pipes[i][1]);
    }
    // Keep the next prompt from overwriting an unterminated line. Captured
    // and redirected bytes remain exact.
    if (partial_line >= 0) (void)!write(partial_line, "\n", 1);
    for (int i = 0; i < 2; ++i) {
#ifdef __APPLE__
        stop_pipe_writer(&streams[i].writer);
#endif
        drop(&streams[i].echo);
        if (streams[i].tail) {
            uint64_t excess = total[i] - limit;
            // No gap yet. Extend the original file so ordinary saved pipes
            // can use all the retained bytes without splicing two sources.
            if (excess <= TAIL_LIMIT) {
                if (write_all(save[i], streams[i].tail, (size_t)excess)) reason = IO_ERROR;
            } else if (save_tails(root, i ? "err.tail" : "out.tail", &streams[i].tail,
                                  &excess, 1, TAIL_LIMIT)) {
                reason = IO_ERROR;
            }
        }
        if (save[i] >= 0 && fsync(save[i])) reason = IO_ERROR;
        drop(&save[i]);
        free(streams[i].tail);
    }
    if (root >= 0 && count > 1 && total[1] &&
        save_tails(root, "stages.err", stage_tails, total + 2, count, STAGE_TAIL_LIMIT))
        reason = IO_ERROR;
    for (size_t i = 0; i < count; ++i) free(stage_tails[i]);
    if (root >= 0 && fsync(root)) reason = IO_ERROR;
    drop(&root);
    int restore_modes = reason != NORMAL;
    for (size_t i = 0; i < launched; ++i) {
        int status;
        pid_t r;
        do { r = waitpid(pids[i], &status, 0); } while (r < 0 && errno == EINTR);
        if (r < 0) reason = IO_ERROR;
        else codes[i] = WIFSIGNALED(status) ? 256 + WTERMSIG(status) : WEXITSTATUS(status);
        if (r < 0 || !WIFEXITED(status) || WEXITSTATUS(status)) restore_modes = 1;
    }
    if (tty_group > 0) {
        if (TEMP_FAILURE_RETRY(tcsetpgrp(0, tty_group))) reason = IO_ERROR;
        if (TEMP_FAILURE_RETRY(fcntl(0, F_SETFL, stdin_flags)) == -1) reason = IO_ERROR;
        if (restore_modes && TEMP_FAILURE_RETRY(tcsetattr(0, TCSANOW, &tty_modes)))
            reason = IO_ERROR;
    }
    for (int i = 0; i < installed; ++i) sigaction(signals[i], &prior[i], NULL);
    // If Ctrl-C arrived during a failing open or spawn, the prompt must
    // still stop the command chain. Never mask an I/O or cleanup failure.
    if ((flags & FOREGROUND) && interrupted &&
        (reason == INPUT_ERROR || reason == OUTPUT_ERROR || reason == LAUNCH ||
         reason == DIRECTORY_REPLACED || reason == DIRECTORY_UNAVAILABLE))
        return INTERRUPTED;
    return reason;
}
