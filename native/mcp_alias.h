// Preserve the final symlink. argv[0] can be arbitrary, and self_path()
// deliberately follows that link to the executable.
#ifdef __APPLE__
#include <mach-o/dyld.h>
#else
#include <sys/auxv.h>
#endif

int32_t blush_mcp_exec_path(uint8_t *buffer, size_t len) {
    if (!buffer || !len || len > INT_MAX) return -1;
#ifdef __APPLE__
    uint32_t size = (uint32_t)len;
    if (_NSGetExecutablePath((char *)buffer, &size)) return -1;
    return (int32_t)strlen((char *)buffer);
#else
    const char *path = (const char *)getauxval(AT_EXECFN);
    if (!path || strlen(path) >= len) return -1;
    memcpy(buffer, path, strlen(path));
    return (int32_t)strlen(path);
#endif
}

// A sandbox can map root-owned ancestors to an overflow UID. Remember the
// exact directory selected before entering it. This permits read-only reuse,
// never creation of new files under an ancestor we cannot verify.
static int mcp_directory_id(const char *bin, char id[48]) {
    struct stat st;
    if (lstat(bin, &st) || !S_ISDIR(st.st_mode) || st.st_uid != geteuid() ||
        (st.st_mode & 0077)) return -1;
    int n = snprintf(id, 48, "%llu:%llu", (unsigned long long)st.st_dev,
                     (unsigned long long)st.st_ino);
    return n > 0 && n < 48 ? 0 : -1;
}

// Walk the resolved cache top down before creating anything. The last
// two levels (hook directory and PATH directory) must both be private.
int32_t blush_mcp_directory(const uint8_t *path, size_t len, int32_t create) {
    char dir[PATH_MAX];
    if (!path || len < 3 || len > sizeof dir || *path != '/' ||
        memchr(path, 0, len) != path + len - 1) return -1;
    memcpy(dir, path, len);
    uid_t uid = geteuid();
    const char *bin = getenv("_BLUSH_MCP_BIN"), *prior = getenv("_BLUSH_MCP_ID");
    char id[48];
    int inherited = !create && bin && prior && !strcmp(dir, bin) &&
                    !mcp_directory_id(dir, id) && !strcmp(id, prior);
    for (char *part = dir + 1; ; ) {
        char *end = strchr(part, '/');
        int private_dir = !end || !strchr(end + 1, '/');
        if (end) *end = 0;
        if (!*part || !strcmp(part, ".") || !strcmp(part, "..")) return -1;
        struct stat st;
        if (lstat(dir, &st)) {
            if (!create || errno != ENOENT || (mkdir(dir, 0700) && errno != EEXIST) ||
                lstat(dir, &st)) return -1;
        }
        if (!S_ISDIR(st.st_mode) || (!inherited && st.st_uid != uid && st.st_uid != 0) ||
            ((st.st_mode & 0022) && !(st.st_mode & S_ISVTX))) return -1;
        if (private_dir && (st.st_uid != uid || (st.st_mode & 0077))) return -1;
        if (!end) return 0;
        *end = '/';
        part = end + 1;
    }
}

int32_t blush_mcp_environment(const uint8_t *words, size_t len) {
    if (!words || !len || len > PTRDIFF_MAX) return -1;
    const uint8_t *end = words + len;
    char *path = word(&words, end), *bin = word(&words, end), *hook = word(&words, end);
    if (!path || !bin || !hook || words != end) return -1;
    if (!*bin) {
        const char *active = getenv("BASH_ENV");
        if (active && !strcmp(active, hook) && unsetenv("BASH_ENV")) return -1;
        return unsetenv("_BLUSH_MCP_BIN") || unsetenv("_BLUSH_MCP_ID") || setenv("PATH", path, 1);
    }
    char id[48];
    if (*bin != '/' || mcp_directory_id(bin, id)) return -1;
    return setenv("PATH", path, 1) || setenv("_BLUSH_MCP_BIN", bin, 1) ||
           setenv("_BLUSH_MCP_ID", id, 1) ||
           (*hook && setenv("BASH_ENV", hook, 0));
}
