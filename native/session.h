// F_GETLK omits the calling process. If a shell replaces itself with
// "blush peers", recognize that process's own descriptor. A forked
// child, a closed FD and a reused FD must all fall through to F_GETLK.
static int presence_descriptor(int fd, const struct stat *entry) {
    const char *value = getenv("_BLUSH_SESSION_FD");
    if (!value) return -1;
    char prefix[48];
    int size = snprintf(prefix, sizeof prefix, "%ld:", (long)getpid());
    if (size <= 0 || (size_t)size >= sizeof prefix ||
        strncmp(value, prefix, (size_t)size)) return -1;
    char *end;
    long held = strtol(value + size, &end, 10);
    struct stat st;
    if (*end || held < 10 || held > INT_MAX || held == fd ||
        fstat((int)held, &st) || st.st_dev != entry->st_dev || st.st_ino != entry->st_ino)
        return -1;
    return (int)held;
}

// POSIX record locks belong to a process. A lock survives exec but is
// never inherited by fork, so detached work cannot keep a dead session
// visible. Multiple terminals may share the same read lock. The listing
// process only probes for a conflicting writer and never acquires one.
int32_t blush_presence(const uint8_t *path, size_t len, int32_t join) {
    if (!path || len < 2 || path[len - 1] || memchr(path, 0, len - 1)) return -1;
    struct stat st;
    if (join < 0) {
        // An exec into another join changes the same process's label.
        // A fork into a nested session must leave the parent registered.
        if (lstat((const char *)path, &st) || !S_ISREG(st.st_mode)) return 0;
        int previous = presence_descriptor(-1, &st);
        if (previous >= 0) close(previous);
        return 0;
    }
    int flags = O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC | (join ? O_RDONLY | O_CREAT : O_RDWR);
    int fd = TEMP_FAILURE_RETRY(open((const char *)path, flags, 0600));
    if (fd < 0) return !join && errno == ENOENT ? 0 : -1;
    int active = -1;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode)) goto done;
    if (join) {
        // Leave common redirection numbers available. Closing any FD for
        // the same file releases this process's locks, so duplicate first.
        int kept = fcntl(fd, F_DUPFD, 64);
        if (kept < 0) kept = fcntl(fd, F_DUPFD, 10);
        close(fd);
        fd = kept;
        if (fd < 0) return -1;
    }
    struct flock lock = {.l_type = join ? F_RDLCK : F_WRLCK, .l_whence = SEEK_SET};
    if (TEMP_FAILURE_RETRY(fcntl(fd, join ? F_SETLK : F_GETLK, &lock))) goto done;
    if (join) {
        char value[64];
        int n = snprintf(value, sizeof value, "%ld:%d", (long)getpid(), fd);
        if (n < 0 || (size_t)n >= sizeof value || setenv("_BLUSH_SESSION_FD", value, 1)) goto done;
        return 1;  // The session now holds this FD through exec.
    }
    active = lock.l_type == F_RDLCK || presence_descriptor(fd, &st) >= 0;
done:
    close(fd);
    return active;
}

// Hand the controlling terminal directly to the session program. No
// proxy, monitor process or interception of terminal input and output.
// The optional Bash initialization is a bounded, built-in program. It
// contains no project paths, mailbox data or caller-supplied shell code.
static int session_source(const uint8_t *init, size_t size) {
    int fds[2];
    if (!init || !size || size > 4096 || pipe2(fds, O_CLOEXEC)) return -1;
    // Only the read end crosses exec. Have Bash close it as the first
    // command after opening /dev/fd/N. Don't occupy a standard stream.
    int source = fcntl(fds[0], F_DUPFD, 10);
    close(fds[0]);
    char reset[48];
    int n = snprintf(reset, sizeof reset, "exec %d<&-\n%s", source,
                     getenv("NOSYSBASHRC") ? "" : "unset NOSYSBASHRC\n");
    int flags = fcntl(fds[1], F_GETFL);
    if (source < 0 || n < 0 || (size_t)n >= sizeof reset || flags < 0 ||
        fcntl(fds[1], F_SETFL, flags | O_NONBLOCK) ||
        write_all(fds[1], reset, (size_t)n) || write_all(fds[1], (const char *)init, size))
        drop(&source);
    close(fds[1]);
    return source;
}

int32_t blush_replace(const uint8_t *words, size_t len, uint64_t argc, const uint8_t *init, size_t size) {
    if (!words || !len || len > PTRDIFF_MAX || !argc || argc > 65536) return EINVAL;
    const uint8_t *end = words + len;
    char *binary = word(&words, end), *home = word(&words, end), *who = word(&words, end);
    if (!binary || !*binary || !home || !who) return EINVAL;
    char **argv = calloc(argc + 5, sizeof(*argv));
    if (!argv) return ENOMEM;
    int error = EINVAL, source = -1;
    char rcfile[48];
    for (size_t i = 0; i < argc; i++)
        if (!(argv[i] = word(&words, end))) goto done;
    if (words != end || !*argv[0]) goto done;
    if (setenv("BLUSH", binary, 1) ||
        (*home && setenv("BLUSH_HOME", home, 1)) ||
        (*who && setenv("BLUSH_AS", who, 1))) goto failed;
    if (size) {
        if (argc != 1 || strcmp(argv[0], "bash")) goto done;
        // An inherited POSIX mode can select a different startup file.
        // Only the managed terminal gets a clean interpreter configuration.
        unsetenv("POSIXLY_CORRECT");
        unsetenv("POSIX_PEDANTIC");
        unsetenv("SHELLOPTS");
        unsetenv("BASHOPTS");
        if (setenv("HISTFILE", "/dev/null", 1)) goto failed;
        source = session_source(init, size);
        if (source < 0) { error = EIO; goto done; }
        // Systems such as NixOS honor this switch for their system bashrc.
        // Use a real startup file. Bootstrapping via an inherited
        // PROMPT_COMMAND leaves PIPESTATUS empty on Bash 5.3.
        if (setenv("NOSYSBASHRC", "1", 0)) goto failed;
        snprintf(rcfile, sizeof rcfile, "/dev/fd/%d", source);
        argv[1] = "--noprofile";
        argv[2] = "--rcfile";
        argv[3] = rcfile;
        argv[4] = "-i";
    }
    error = literal_command(NULL, argv[0], NULL, NULL, argv, environ);
    goto done;
failed:
    error = errno;
done:
    drop(&source);
    free(argv);
    return error;
}
