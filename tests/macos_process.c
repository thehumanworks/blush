// Synchronize only with the Blush processes launched by the test suite.
#include <libproc.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/proc_info.h>
#include <unistd.h>

int main(int argc, char **argv) {
    if (argc != 3 && argc != 4) return 2;
    int pid = atoi(argv[1]);
    if (pid <= 1) return 2;
    if (!strcmp(argv[2], "path")) {
        char name[PROC_PIDPATHINFO_MAXSIZE];
        if (proc_pidpath(pid, name, sizeof(name)) <= 0) return 1;
        puts(name);
        return 0;
    }
    // Blush creates its kqueue while holding the home lock. Acquiring
    // the same lock after observing the queue establishes that registration
    // finished, even if the reader isn't inside pselect at this instant.
    struct proc_fdinfo files[256];
    int readers = argc == 4 ? atoi(argv[3]) : 1;
    int size = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, files, sizeof(files));
    if (size <= 0) { perror("proc_pidinfo"); return 2; }
    for (int i = 0; i < size / (int)sizeof(*files); ++i) {
        if (files[i].proc_fdtype != PROX_FDTYPE_KQUEUE) continue;
        if (--readers > 0) continue;
        int lock = open(argv[2], O_RDONLY);
        if (lock < 0) return 1;
        int ready = flock(lock, LOCK_EX | LOCK_NB) == 0;
        close(lock);
        return ready ? 0 : 1;
    }
    return 1;
}
