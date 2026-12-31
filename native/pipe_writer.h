// On Darwin dup shares the caller's O_NONBLOCK flag, and another writer
// can fill a pipe between poll and write. Keep blocking writes off the
// supervisor thread. Each active pipe borrows one existing echo buffer.
#include <pthread.h>
#include <stdatomic.h>

struct pipe_writer {
    pthread_t thread;
    int channel[2], output;
    const char *data;
    _Atomic size_t length;
    int started;
};

// The socket carries one wakeup and one acknowledgement per chunk. The
// atomic length transfers exclusive access to the buffer in each direction.
static void *write_pipe(void *arg) {
    struct pipe_writer *w = arg;
    int fd = w->channel[1];
    char event;
    while (read(fd, &event, 1) == 1) {
        size_t size = atomic_load_explicit(&w->length, memory_order_acquire);
        if (!size) goto failed;
        size_t at = 0;
        while (at < size) {
            ssize_t n = write(w->output, w->data + at, size - at);
            if (n < 0 && errno == EINTR) continue;
            if (n < 0 && errno == EAGAIN) {
                struct pollfd pipe = {w->output, POLLOUT, 0};
                if (TEMP_FAILURE_RETRY(poll(&pipe, 1, -1)) > 0 && (pipe.revents & POLLOUT)) continue;
            }
            if (n <= 0) goto failed;
            at += (size_t)n;
        }
        atomic_store_explicit(&w->length, 0, memory_order_release);
        if (write(fd, &event, 1) != 1) break;
    }
failed:
    // A failed destination also wakes the supervisor, without a success byte.
    shutdown(fd, SHUT_RDWR);
    return NULL;
}

static int start_pipe_writer(struct pipe_writer *w, int output, const char *data) {
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, w->channel)) return -1;
    w->output = output;
    w->data = data;
    atomic_init(&w->length, 0);
    // Only the main thread handles terminal signals. No child inherits
    // these descriptors. The writer is created after pipeline launch.
    sigset_t mask, prior;
    sigfillset(&mask);
    if (fcntl(w->channel[0], F_SETFD, FD_CLOEXEC) ||
        fcntl(w->channel[1], F_SETFD, FD_CLOEXEC) ||
        pthread_sigmask(SIG_BLOCK, &mask, &prior)) goto failed;
    int rc = pthread_create(&w->thread, NULL, write_pipe, w);
    int restored = pthread_sigmask(SIG_SETMASK, &prior, NULL);
    if (rc) goto failed;
    w->started = 1;
    return restored ? -1 : 0;
failed:
    close(w->channel[0]);
    close(w->channel[1]);
    return -1;
}

static int submit_pipe_write(struct pipe_writer *w, int output, const char *data, size_t size) {
    if (!w->started && start_pipe_writer(w, output, data)) return -1;
    atomic_store_explicit(&w->length, size, memory_order_release);
    return TEMP_FAILURE_RETRY(send(w->channel[0], "+", 1, MSG_DONTWAIT)) == 1 ? 0 : -1;
}

static int finish_pipe_write(struct pipe_writer *w) {
    char event;
    if (TEMP_FAILURE_RETRY(recv(w->channel[0], &event, 1, MSG_DONTWAIT)) != 1) return -1;
    return atomic_load_explicit(&w->length, memory_order_acquire) == 0 ? 0 : -1;
}

static void stop_pipe_writer(struct pipe_writer *w) {
    if (!w->started) return;
    // Read, write and poll are deferred cancellation points. Join before
    // closing the destination, releasing the buffer or restoring SIGPIPE.
    pthread_cancel(w->thread);
    pthread_join(w->thread, NULL);
    close(w->channel[0]);
    close(w->channel[1]);
}
