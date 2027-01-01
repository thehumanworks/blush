// Open only the operator's chosen regular file. A FIFO must never stall
// unrelated commands, and validation must apply to the bytes we actually read.
int32_t blush_mcp_config(const uint8_t *path, size_t len, uint8_t *buffer, size_t size) {
    if (!path || len < 2 || path[0] != '/' || path[len - 1] || memchr(path, 0, len - 1) ||
        !buffer || !size || size > INT32_MAX) return -2;
    int fd = TEMP_FAILURE_RETRY(open((const char *)path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC));
    if (fd < 0) return errno == ENOENT ? -1 : -2;
    struct stat st;
    int32_t result = -2;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == geteuid() && !(st.st_mode & 0022)) {
        size_t used = 0;
        while (used < size) {
            ssize_t n = TEMP_FAILURE_RETRY(read(fd, buffer + used, size - used));
            if (n < 0) goto done;
            if (!n) break;
            used += (size_t)n;
        }
        result = (int32_t)used;
    }
done:
    close(fd);
    return result;
}

// Only a one-shot MCP command uses this hook. Give the transport a chance
// to cancel its operation and reap the server before this process exits.
int32_t blush_mcp_watch(void) {
    struct sigaction act = {.sa_handler = stop_waiting};
    sigemptyset(&act.sa_mask);
    return sigaction(SIGINT, &act, NULL) || sigaction(SIGTERM, &act, NULL) ||
           sigaction(SIGHUP, &act, NULL);
}

// Supervised clients can disappear via SIGKILL. Run in a dedicated group
// created by spawn_io, with the configured cwd, env and stdio already in
// place. Only this group's leader can terminate the group on parent loss.
int32_t blush_mcp_stdio_leader(uint64_t parent, const uint8_t *words, size_t len, uint64_t argc) {
    if (getpgrp() != getpid() || !parent || parent != (uint64_t)getppid() ||
        !words || !len || len > PTRDIFF_MAX || !argc || argc > len || *words != '/') return -1;
    struct sigaction act = {.sa_handler = stop_waiting};
    sigemptyset(&act.sa_mask);
    if (sigaction(SIGTERM, &act, NULL)) return -1;
    sigset_t term;
    sigemptyset(&term);
    sigaddset(&term, SIGTERM);
    if (sigprocmask(SIG_UNBLOCK, &term, NULL)) return -1;
    const uint8_t *end = words + len;
    char **argv = calloc(argc + 1, sizeof(*argv));
    if (!argv) return -1;
    for (uint64_t i = 0; i < argc; ++i) {
        if (!(argv[i] = word(&words, end))) { free(argv); return -1; }
    }
    pid_t pid;
    int rc = words == end ? posix_spawn(&pid, argv[0], NULL, NULL, argv, environ) : EINVAL;
    free(argv);
    if (rc) return -1;
    close(STDIN_FILENO);
    close(STDOUT_FILENO);
    // A package runner may exit and leave its server using the pipes.
    // Remain the group leader until the client explicitly finishes or
    // disappears. No unrelated group can acquire this PID in the meantime.
    int reaped = 0, status;
    const struct timespec tick = {.tv_nsec = 10000000};
    while (!waiting_interrupt && parent == (uint64_t)getppid()) {
        if (!reaped) reaped = TEMP_FAILURE_RETRY(waitpid(pid, &status, WNOHANG)) != 0;
        nanosleep(&tick, NULL);
    }
    // Allow a cooperative server to handle EOF. Reap even a stubborn
    // direct child before the client's separate group cleanup deadline.
    for (int i = 0; !reaped && i < 6 && parent == (uint64_t)getppid(); ++i) {
        reaped = TEMP_FAILURE_RETRY(waitpid(pid, &status, WNOHANG)) != 0;
        if (!reaped) nanosleep(&tick, NULL);
    }
    if (!reaped) {
        kill(pid, SIGKILL);
        TEMP_FAILURE_RETRY(waitpid(pid, &status, 0));
    }
    if (parent != (uint64_t)getppid()) kill(-getpid(), SIGKILL);
    return 0;
}
