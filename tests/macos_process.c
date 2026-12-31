// Synchronize only with the Blush processes launched by the test suite.
#include <libproc.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/proc_info.h>

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    int pid = atoi(argv[1]);
    if (pid <= 1) return 2;
    if (!strcmp(argv[2], "path")) {
        char name[PROC_PIDPATHINFO_MAXSIZE];
        if (proc_pidpath(pid, name, sizeof(name)) <= 0) return 1;
        puts(name);
        return 0;
    }
    // Each reader has a store directory, WAL and, for output, a job
    // directory and its captures. Observe the wait after registration.
    struct proc_fdinfo files[256];
    int size = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, files, sizeof(files));
    int selected = 0, vnodes = 0;
    for (int i = 0; i < size / (int)sizeof(*files); ++i) {
        if (files[i].proc_fd < 3) continue;
        if (files[i].proc_fdtype == PROX_FDTYPE_VNODE) vnodes++;
        if (files[i].proc_fdtype != PROX_FDTYPE_KQUEUE) continue;
        struct kqueue_fdinfo info;
        if (proc_pidfdinfo(pid, files[i].proc_fd, PROC_PIDFDKQUEUEINFO, &info, sizeof(info)) == sizeof(info))
            selected |= info.kqueueinfo.kq_state & PROC_KQUEUE_SELECT;
    }
    return selected && vnodes >= 2 * atoi(argv[2]) ? 0 : 1;
}
