// Both execvp and Darwin's posix_spawnp can hand executable text without
// a shebang to a shell. Search PATH once with no interpreter fallback.
// A null pid means the process is replacing itself.
static int literal_path(pid_t *pid, const char *file, const posix_spawn_file_actions_t *actions,
                        const posix_spawnattr_t *attr, char **argv, char **env) {
    if (pid) return posix_spawn(pid, file, actions, attr, argv, env);
    // A PATH alias of this executable must not send the same -c back
    // through the dispatcher. This also catches a hard link named bash.
    if (!strcmp(argv[0], "bash")) {
        const char *self = getenv("BLUSH");
        struct stat exe, candidate;
        if (self && !stat(file, &candidate) && !stat(self, &exe) &&
            exe.st_dev == candidate.st_dev && exe.st_ino == candidate.st_ino) return ELOOP;
    }
    execve(file, argv, env);
    return errno;
}

static int literal_command(pid_t *pid, const char *program, const posix_spawn_file_actions_t *actions,
                         const posix_spawnattr_t *attr, char **argv, char **env) {
    if (strchr(program, '/')) return literal_path(pid, program, actions, attr, argv, env);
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
            int rc = literal_path(pid, file, actions, attr, argv, env);
            if (rc == EACCES) denied = 1;
            else if (rc != ENOENT && rc != ENOTDIR) return rc;
        }
        if (!end) return denied ? EACCES : ENOENT;
        path = end + 1;
    }
}
