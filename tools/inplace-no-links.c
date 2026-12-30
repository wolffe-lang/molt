/* Test only: report that the process tried to link, then refuse like a
 * filesystem without hard links. Every write stays under the row's HOME. */
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <unistd.h>

static int unsupported(void) {
    const char *name = getenv("LINK_WITNESS");
    if (name) {
        int fd = open(name, O_WRONLY | O_CREAT, 0600);
        if (fd >= 0) close(fd);
    }
    errno = EOPNOTSUPP;
    return -1;
}

int link(const char *from, const char *to) {
    (void)from;
    (void)to;
    return unsupported();
}

int linkat(int oldfd, const char *from, int newfd, const char *to, int flags) {
    (void)oldfd;
    (void)from;
    (void)newfd;
    (void)to;
    (void)flags;
    return unsupported();
}
