// Pause the actual supervisor just before the first write to its echo
// pipe. The parent fills the pipe in this interval. All I/O is real.
#define _GNU_SOURCE
#include <fcntl.h>
#include <signal.h>
#include <sys/stat.h>
#include <limits.h>
#include <stdio.h>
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

static int interrupt_on_open;
static int swap_on_open;
static void before_open(void) {
    if (swap_on_open) {
        swap_on_open = 0;
        if (rename("../api", "../moved") || rename("../new", "../api")) _exit(87);
    }
    if (interrupt_on_open) {
        interrupt_on_open = 0;
        if (raise(SIGINT)) _exit(84);
    }
}

#define open(...) (before_open(), open(__VA_ARGS__))
#define write competing_write
#include "../native/pipeline.c"
#undef write
#undef open

// The first open in this private pipeline occurs after cwd validation.
// Replace its path at that boundary and exercise both redirects and stages.
static int swap_checkout(void) {
    char words[PATH_MAX + 64];
    const char fields[] = "\0\0source\0out\0write\0cat\0cat\0-\0marker";
    if (!getcwd(words, PATH_MAX)) return 88;
    size_t offset = strlen(words) + 1;
    memcpy(words + offset, fields, sizeof(fields));
    uint64_t sizes[] = {1, 3}, totals[4];
    int32_t codes[] = {-4096, -4096};
    swap_on_open = 1;
    int rc = blush_pipeline((const uint8_t *)words, offset + sizeof(fields), sizes, 2,
                            codes, 2, totals, 4, 3000, 65536, FOREGROUND);
    return rc != NORMAL || swap_on_open || codes[0] || codes[1];
}

static int pending_interrupt(void) {
    if (chdir("/")) return 86;
    int32_t code = -4096;
    uint64_t totals[3];
    // SIGINT reached the prompt before the supervisor installed its
    // handlers. This foreground request must not launch or consume a PID.
    const uint8_t pending[] = "/\0\0\0\0\0\0true";
    uint64_t one = 1;
    if (blush_interactive() || raise(SIGINT)) return 81;
    if (blush_pipeline(pending, sizeof pending, &one, 1, &code, 1, totals, 3,
                       600, 65536, FOREGROUND) != INTERRUPTED || code != -4096 ||
        blush_interrupted()) return 82;
    const uint8_t missing[] = "/\0\0\0/dev/null/missing\0\0\0true";
    if (raise(SIGINT) || blush_pipeline(missing, sizeof missing, &one, 1, &code, 1, totals, 3,
                                        600, 65536, FOREGROUND) != INTERRUPTED ||
        code != -4096 || blush_interrupted()) return 83;
    // Deliver after handler installation, as the redirect base opens.
    interrupt_on_open = 1;
    if (blush_pipeline(missing, sizeof missing, &one, 1, &code, 1, totals, 3,
                       600, 65536, FOREGROUND) != INTERRUPTED ||
        interrupt_on_open || code != -4096 || blush_interrupted()) return 85;
    return 0;
}

// A startup file must be fully available before Bash exists. Test the
// advertised boundary, including the generated fd-closing prefix, without
// a reader or a filesystem path. Repeated opens must not leak descriptors.
static int startup_source(void) {
    uint8_t bytes[65537];
    for (size_t i = 0; i < sizeof bytes; ++i) bytes[i] = 'a' + i % 26;
    int first = -1;
    // No other descriptors should open or close during this test.
    int open_before[256];
    for (int fd = 0; fd < 256; ++fd) open_before[fd] = fcntl(fd, F_GETFD);
    for (int trial = 0; trial < 8; ++trial) {
        if (trial & 1) setenv("NOSYSBASHRC", "original", 1);
        else unsetenv("NOSYSBASHRC");
        size_t size = (trial & 2) ? 65536 : 4085;
        int fd = session_source(bytes, size);
        if (fd < 10 || (fcntl(fd, F_GETFD) & FD_CLOEXEC)) return 89;
        if (first < 0) first = fd;
        else if (fd != first) return 94;
        char prefix[48];
        int prefix_len = snprintf(prefix, sizeof prefix, "exec %d<&-\n%s", fd,
                                  (trial & 1) ? "" : "unset NOSYSBASHRC\n");
        size_t count = 0;
        char part[257];
        ssize_t got;
        while ((got = read(fd, part, sizeof part)) > 0) {
            for (ssize_t i = 0; i < got; ++i, ++count) {
                if (count >= size + (size_t)prefix_len) return 90;
                char expected = count < (size_t)prefix_len ? prefix[count] : (char)bytes[count - prefix_len];
                if (part[i] != expected) return 91;
            }
        }
        if (got < 0 || count != size + (size_t)prefix_len) return 92;
        close(fd);
        for (int check = 0; check < 256; ++check)
            if (fcntl(check, F_GETFD) != open_before[check]) return 95;
    }
    if (session_source(bytes, 0) != -1 || session_source(bytes, sizeof bytes) != -1) return 93;
    return 0;
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "startup")) return startup_source();
    if (argc == 2 && !strcmp(argv[1], "swap")) return swap_checkout();
    if (argc == 2 && !strcmp(argv[1], "interrupt")) return pending_interrupt();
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
