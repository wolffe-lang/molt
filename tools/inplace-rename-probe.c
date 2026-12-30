/* Mac fixture: stop only this process, before the final in-place rename.
 * Neither the editor nor its Linux interruption test uses this library. */
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#ifdef RECORD_SMOKE_DRIVER
int main(int argc, char **argv) {
    if (argc != 2) return 64;
    if (strcmp(argv[1], "link") == 0) {
        if (unlink("input.bak") && errno != ENOENT) return 65;
        if (link("input", "input.bak")) return 66;
    } else if (strcmp(argv[1], "rename") == 0) {
        if (rename("input", "input.bak")) return 67;
    } else return 64;
    FILE *edited = fopen("edited", "w");
    if (!edited) return 65;
    if (fputs("baa\n", edited) == EOF || fclose(edited) == EOF) return 65;
    return rename("edited", "input") != 0;
}
#else
static int contents(const char *name, const char *want) {
    char buf[8];
    int fd = open(name, O_RDONLY);
    if (fd < 0) return errno == ENOENT ? -1 : -2;
    ssize_t n = read(fd, buf, sizeof(buf));
    close(fd);
    return n == (ssize_t)strlen(want) && memcmp(buf, want, (size_t)n) == 0 ? 1 : 0;
}

static int stop_before_install(const char *from, const char *to) {
    if (getenv("MOLT_RECORD_INTERRUPT") && strcmp(to, "input") == 0 && strcmp(from, to) != 0) {
        const int backup = contents("input.bak", "aaa\n");
        const int original = contents("input", "aaa\n");
        fprintf(stderr, "WITNESS before-install backup=%d original=%d\n", backup, original);
        fflush(stderr);
        if (backup != 1 || (original != 1 && original != -1)) _exit(68);
        if (raise(SIGINT)) _exit(69);
        _exit(70);
    }
    return rename(from, to);
}

__attribute__((used, section("__DATA,__interpose")))
static const struct { const void *replacement; const void *replacee; } rename_probe = {
    (const void *)stop_before_install, (const void *)rename
};
#endif
