// A directory vnode reports name changes. Appends need a watch on the
// file itself. Keep the directories armed while refreshing those files.
#include <dirent.h>
#include <fnmatch.h>
#include <limits.h>
#include <sys/event.h>
#include <sys/select.h>

struct watch_file {
    int fd;
    struct watch_file *next;
};

struct watch {
    DIR *store, *job;
    struct watch_file *files;
};

// Only the main thread owns readers. A prompt and a builtin can coexist.
static struct watch *watches[FD_SETSIZE];

static void clear_files(struct watch *w) {
    while (w->files) {
        struct watch_file *file = w->files;
        w->files = file->next;
        drop(&file->fd); // close also removes its kevent
        free(file);
    }
}

void blush_unwatch(int32_t fd) {
    if (fd < 0 || fd >= FD_SETSIZE || !watches[fd]) return;
    struct watch *w = watches[fd];
    watches[fd] = NULL;
    drop(&fd);
    clear_files(w);
    if (w->store) closedir(w->store);
    if (w->job) closedir(w->job);
    free(w);
}

enum { VNODE_LOST = NOTE_DELETE | NOTE_RENAME | NOTE_REVOKE };

static int arm_vnode(int queue, int fd, int stream) {
    struct kevent change;
    EV_SET(&change, fd, EVFILT_VNODE, EV_ADD | EV_CLEAR,
           NOTE_WRITE | NOTE_EXTEND | VNODE_LOST, 0, (void *)(intptr_t)stream);
    return TEMP_FAILURE_RETRY(kevent(queue, &change, 1, NULL, 0, NULL));
}

static int arm_file(int queue, DIR *dir, const char *name, int stream) {
    int fd = openat(dirfd(dir), name, O_EVTONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
    // Captures may not exist yet. A WAL may disappear during rotation.
    if (fd < 0) return errno == ENOENT ? 0 : -1;
    struct stat st;
    struct watch_file *file = malloc(sizeof(*file));
    if (!file || fstat(fd, &st) || !S_ISREG(st.st_mode) || arm_vnode(queue, fd, stream)) {
        free(file);
        drop(&fd);
        return -1;
    }
    struct watch *w = watches[queue];
    *file = (struct watch_file){fd, w->files};
    w->files = file;
    return 0;
}

static int arm_files(int queue) {
    struct watch *w = watches[queue];
    clear_files(w);
    rewinddir(w->store);
    for (;;) {
        errno = 0;
        struct dirent *entry = readdir(w->store);
        if (!entry) {
            if (errno) return -1;
            break;
        }
        if (!fnmatch("wal-*.log", entry->d_name, 0) &&
            arm_file(queue, w->store, entry->d_name, 0)) return -1;
    }
    if (w->job && (arm_file(queue, w->job, "out", STDOUT_FILENO) ||
                   arm_file(queue, w->job, "err", STDERR_FILENO))) return -1;
    return 0;
}

static int watch_path(const uint8_t *path, size_t len) {
    return path && len && len <= PATH_MAX && path[0] == '/' &&
           memchr(path, 0, len) == path + len - 1;
}

static int same_dir(DIR *dir, const char *path, struct stat *pinned) {
    struct stat current;
    return !fstat(dirfd(dir), pinned) && !stat(path, &current) &&
           current.st_dev == pinned->st_dev && current.st_ino == pinned->st_ino;
}

int32_t blush_watch(const uint8_t *store, size_t len, int32_t existing,
                    const uint8_t *job, size_t job_len, int32_t *ids, size_t count) {
    if (!ids || count != 2 || !watch_path(store, len) ||
        (job_len && !watch_path(job, job_len))) return -1;
    int fd = existing;
    if (existing < 0) {
        fd = kqueue();
        if (fd < 0) return -1;
        if (fd >= FD_SETSIZE || fcntl(fd, F_SETFD, FD_CLOEXEC) < 0 ||
            !(watches[fd] = calloc(1, sizeof(struct watch)))) {
            drop(&fd);
            return -1;
        }
        struct watch *w = watches[fd];
        w->store = opendir((const char *)store);
        if (job_len) w->job = opendir((const char *)job);
        if (!w->store || (job_len && !w->job) || arm_vnode(fd, dirfd(w->store), 0) ||
            (w->job && arm_vnode(fd, dirfd(w->job), 0)) || arm_files(fd)) goto failed;
    }
    if (fd >= FD_SETSIZE || !watches[fd]) return -1;
    struct watch *w = watches[fd];
    int db = dirfd(w->store), run = w->job ? dirfd(w->job) : -1;
    // Check each role against its pinned inode even after a parent rename
    // (which need not generate any event on these directories).
    struct stat a, b;
    if (!!job_len != !!w->job || (existing >= 0 && (ids[0] != db || ids[1] != run)) ||
        !same_dir(w->store, (const char *)store, &a) ||
        (w->job && (!same_dir(w->job, (const char *)job, &b) ||
                    (a.st_dev == b.st_dev && a.st_ino == b.st_ino)))) goto failed;
    ids[0] = db;
    ids[1] = run;
    return fd;
failed:
    if (existing < 0) blush_unwatch(fd);
    return -1;
}

static int watch_events(int fd, int stream) {
    if (fd < 0 || fd >= FD_SETSIZE || !watches[fd]) return WATCH_LOST;
    struct watch *w = watches[fd];
    enum { BATCH = 32 };
    struct kevent events[BATCH];
    const struct timespec zero = {0};
    int n = TEMP_FAILURE_RETRY(kevent(fd, NULL, 0, events, BATCH, &zero));
    if (n < 0) return WATCH_LOST;
    int changed = 0, refresh = 0;
    for (int i = 0; i < n; i++) {
        struct kevent *e = &events[i];
        if (e->flags & EV_ERROR) return WATCH_LOST;
        int dir = (int)e->ident == dirfd(w->store) || (w->job && (int)e->ident == dirfd(w->job));
        int lost = (e->flags & EV_EOF) || (e->fflags & VNODE_LOST);
        if (dir && lost) return WATCH_LOST;
        if (dir || lost) refresh = 1;
        if (!stream || !e->udata || (intptr_t)e->udata == stream) changed = STORE_CHANGED;
    }
    // Replacing file watches may discard pending writes. Always resample
    // after arming, including when only the opposite stream was replaced.
    if (refresh) return arm_files(fd) ? WATCH_LOST : STORE_CHANGED;
    return changed;
}
