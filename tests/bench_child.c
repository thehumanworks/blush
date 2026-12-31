// Use the same clock as the parent. One timestamp per effect, immediately
// before the final write and process exit. No Blush hooks or shared memory.
#ifdef __APPLE__
#define _DARWIN_C_SOURCE
#else
#define _POSIX_C_SOURCE 200809L
#endif
#include <fcntl.h>
#include <stdint.h>
#include <time.h>
#include <unistd.h>
#ifdef __APPLE__
#include <stdio.h>
#include <sys/mount.h>
#endif

int main(int argc, char **argv) {
#ifdef __APPLE__
    if (argc == 2) {
        struct statfs fs;
        if (statfs(argv[1], &fs)) return 1;
        return puts(fs.f_fstypename) < 0;
    }
#else
    (void)argc;
    (void)argv;
#endif
    struct timespec ts;
    int fd = open("effects", O_APPEND | O_WRONLY);
    if (fd < 0 || write(STDOUT_FILENO, "7\n", 2) != 2 || clock_gettime(CLOCK_MONOTONIC, &ts))
        return 1;
    uint64_t stamp = (uint64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
    return write(fd, &stamp, sizeof stamp) != sizeof stamp;
}
