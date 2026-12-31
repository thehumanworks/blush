// A directory vnode reports name changes. Appends need a watch on the
// file itself. Keep the directories armed while refreshing those files.
#include <fnmatch.h>
#include <sys/event.h>
#include <sys/select.h>

struct watch_file {
    int fd;
    struct watch_file *next;
};

static void clear_files(struct watch *w) {
    while (w->files) {
        struct watch_file *file = w->files;
        w->files = file->next;
        drop(&file->fd); // close also removes its kevent
        free(file);
    }
}

enum { VNODE_LOST = NOTE_DELETE | NOTE_RENAME | NOTE_REVOKE };

static int arm_vnode(int queue, int fd, int stream) {
    struct kevent change;
    EV_SET(&change, fd, EVFILT_VNODE, EV_ADD | EV_CLEAR,
           NOTE_WRITE | NOTE_EXTEND | VNODE_LOST, 0, (void *)(intptr_t)stream);
    return TEMP_FAILURE_RETRY(kevent(queue, &change, 1, NULL, 0, NULL));
}

static int arm_file(struct watch *w, DIR *dir, const char *name, int stream) {
    int fd = openat(dirfd(dir), name, O_EVTONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
    // Captures may not exist yet. A WAL may disappear during rotation.
    if (fd < 0) return errno == ENOENT ? 0 : -1;
    struct stat st;
    struct watch_file *file = malloc(sizeof(*file));
    if (!file || fstat(fd, &st) || !S_ISREG(st.st_mode) || arm_vnode(w->fd, fd, stream)) {
        free(file);
        drop(&fd);
        return -1;
    }
    *file = (struct watch_file){fd, w->files};
    w->files = file;
    return 0;
}

static int arm_files(struct watch *w) {
    DIR *store = w->dirs[0];
    clear_files(w);
    rewinddir(store);
    for (;;) {
        errno = 0;
        struct dirent *entry = readdir(store);
        if (!entry) {
            if (errno) return -1;
            break;
        }
        if (!fnmatch("wal-*.log", entry->d_name, 0) &&
            arm_file(w, store, entry->d_name, 0)) return -1;
    }
    for (size_t i = 1; i < w->count; i++)
        if (((w->streams[i] & 1) && arm_file(w, w->dirs[i], "out", STDOUT_FILENO)) ||
            ((w->streams[i] & 2) && arm_file(w, w->dirs[i], "err", STDERR_FILENO))) return -1;
    return 0;
}

enum { DIRECTORY_EVENT = -1 };

static int arm_watch(struct watch *w, const char **paths, int initial) {
    if (initial) {
        w->fd = kqueue();
        if (w->fd < 0 || w->fd >= FD_SETSIZE || fcntl(w->fd, F_SETFD, FD_CLOEXEC) < 0)
            return -1;
        for (size_t i = 0; i < w->count; i++) {
            w->dirs[i] = opendir(paths[i]);
            if (!w->dirs[i]) return -1;
            w->ids[i] = dirfd(w->dirs[i]);
            if (arm_vnode(w->fd, w->ids[i], DIRECTORY_EVENT)) return -1;
        }
        if (arm_files(w)) return -1;
    }
    // A parent rename need not generate any event on these directories.
    struct stat pinned[MAX_WATCH_DIRS], current;
    for (size_t i = 0; i < w->count; i++) {
        if (fstat(w->ids[i], &pinned[i]) || stat(paths[i], &current) ||
            current.st_dev != pinned[i].st_dev || current.st_ino != pinned[i].st_ino) return -1;
        for (size_t j = 0; j < i; j++)
            if (current.st_dev == pinned[j].st_dev && current.st_ino == pinned[j].st_ino)
                return -1;
    }
    return 0;
}

static int watch_events(int fd) {
    struct watch *w = *watch_slot(fd);
    if (!w) return WATCH_LOST;
    enum { BATCH = 32 };
    struct kevent events[BATCH];
    const struct timespec zero = {0};
    int n = TEMP_FAILURE_RETRY(kevent(fd, NULL, 0, events, BATCH, &zero));
    if (n < 0) return WATCH_LOST;
    int refresh = 0;
    for (int i = 0; i < n; i++) {
        struct kevent *e = &events[i];
        if (e->flags & EV_ERROR) return WATCH_LOST;
        int dir = (intptr_t)e->udata == DIRECTORY_EVENT;
        int lost = (e->flags & EV_EOF) || (e->fflags & VNODE_LOST);
        if (dir && lost) return WATCH_LOST;
        if (dir || lost) refresh = 1;
    }
    // Replacing file watches may discard pending writes. Always resample
    // after arming, including when only the opposite stream was replaced.
    if (refresh) return arm_files(w) ? WATCH_LOST : STORE_CHANGED;
    return n ? STORE_CHANGED : 0;
}
