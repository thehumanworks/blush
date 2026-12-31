// Pause the actual supervisor just before the first write to its echo
// pipe. The parent fills the pipe in this interval. All I/O is real.
#define _GNU_SOURCE
#include <sys/stat.h>
#include <limits.h>
#include <unistd.h>

static int gate;
static ssize_t competing_write(int fd, const void *data, size_t size) {
    struct stat st;
    if (size == PIPE_BUF && !fstat(fd, &st) && S_ISFIFO(st.st_mode)) {
        char ack;
        if (write(gate, "?", 1) != 1 || read(gate, &ack, 1) != 1 || ack != '!') _exit(71);
    }
    return write(fd, data, size);
}

#define write competing_write
#include "../native/pipeline.c"
#undef write

int main(int argc, char **argv) {
    if (argc != 3) return 72;
    if (!strcmp(argv[1], "stage")) {
        alarm(6);
        char bytes[PIPE_BUF];
        memset(bytes, 'X', sizeof(bytes));
        if (write(1, bytes, sizeof(bytes)) != sizeof(bytes)) return 73;
        for (;;) pause();
    }
    gate = atoi(argv[2]);
    if (fcntl(gate, F_SETFD, FD_CLOEXEC)) return 74;
    int expected = !strcmp(argv[1], "timeout") ? DEADLINE : CANCELLED;
    char cwd[PATH_MAX], words[PATH_MAX * 2 + 32];
    if (!getcwd(cwd, sizeof(cwd))) return 75;
    int len = snprintf(words, sizeof(words), "%s%c%c.%c%c%c%c%s%cstage%c-", cwd, 0, 0, 0, 0, 0, 0, argv[0], 0, 0);
    if (len < 0 || (size_t)len >= sizeof(words)) return 76;
    uint64_t sizes[] = {3}, totals[3];
    int32_t code = -4096;
    int outcome = blush_pipeline((const uint8_t *)words, len + 1, sizes, 1, &code, 1, totals, 3,
                                 expected == DEADLINE ? 600 : 0, 65536, FOREGROUND | ECHO_OUTPUT);
    if (outcome != expected || code != 256 + SIGKILL) return 77;
    if (totals[0] != PIPE_BUF || totals[1] || totals[2]) return 78;
    if (waitpid(-1, NULL, WNOHANG) != -1 || errno != ECHILD) return 79;
    // Stay alive so the parent can distinguish cleanup from process exit.
    close(1);
    char ack;
    if (write(gate, "+", 1) != 1 || read(gate, &ack, 1) != 1 || ack != '!') return 80;
    return 0;
}
