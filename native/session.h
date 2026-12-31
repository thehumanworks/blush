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
