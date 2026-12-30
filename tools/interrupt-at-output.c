/* Linux test helper: interrupt only the direct child whose output is observed.
 * Usage: trigger DIR PREFIX default|ignore SIGNAL PROGRAM [ARG ...]
 */
#include <dirent.h>
#include <errno.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifndef INTERRUPT_PREFLIGHT_ONLY
#include <sys/ptrace.h>
#endif
#include <sys/wait.h>
#include <unistd.h>

static void die(const char *what) {
    perror(what);
    exit(70);
}

static bool published(const char *dir, const char *prefix) {
    DIR *d = opendir(dir);
    if (!d) die("open witness directory");
    const size_t width = strlen(prefix);
    bool found = false;
    for (;;) {
        errno = 0;
        struct dirent *entry = readdir(d);
        if (!entry) {
            if (errno) die("read witness directory");
            break;
        }
        if (strncmp(entry->d_name, prefix, width) == 0) {
            found = true;
            break;
        }
    }
    if (closedir(d)) die("close witness directory");
    return found;
}

/* Keep mode selection independent of ptrace. The portable preflight can be
 * built and exercised directly even on a non-Linux development machine. */
static int preflight(int argc, char **argv, int *sig, long *at) {
    if (argc < 6) {
        fprintf(stderr, "REFUSED trigger: expected DIR PREFIX default|ignore SIGNAL PROGRAM; got %d arguments\n", argc - 1);
        return 64;
    }
    if (strcmp(argv[3], "default") && strcmp(argv[3], "ignore")) {
        fprintf(stderr, "REFUSED trigger: expected disposition default or ignore; got '%s'\n", argv[3]);
        return 64;
    }
    char *end = NULL;
    errno = 0;
    const long parsed_sig = strtol(argv[4], &end, 10);
    if (errno || end == argv[4] || *end || (parsed_sig != SIGINT && parsed_sig != SIGHUP)) {
        fprintf(stderr, "REFUSED trigger: expected SIGINT (%d) or SIGHUP (%d); got '%s'\n", SIGINT, SIGHUP, argv[4]);
        return 64;
    }
    *sig = (int)parsed_sig;
    const char *control = getenv("INTERRUPT_AT_STOP");
    *at = 0;
    if (control) {
        errno = 0;
        *at = strtol(control, &end, 10);
        if (errno || end == control || *end || *at < 1) {
            fprintf(stderr, "REFUSED trigger: INTERRUPT_AT_STOP must be a positive integer; got '%s'\n", control);
            return 64;
        }
    } else if (published(argv[1], argv[2])) {
        fprintf(stderr, "REFUSED trigger: marker prefix '%s' already exists in '%s' (marker mode)\n", argv[2], argv[1]);
        return 65;
    }
    return 0;
}

int main(int argc, char **argv) {
    int sig = 0;
    long at = 0;
    const int refused = preflight(argc, argv, &sig, &at);
    if (refused) return refused;
#ifdef INTERRUPT_PREFLIGHT_ONLY
    fprintf(stderr, "PREFLIGHT trigger: mode=%s signal=%d stop=%ld\n", at ? "numbered" : "marker", sig, at);
    return 0;
#else
    const pid_t child = fork();
    if (child < 0) die("fork");
    if (!child) {
        sigset_t one;
        if (sigemptyset(&one) || sigaddset(&one, sig) || sigprocmask(SIG_UNBLOCK, &one, NULL)) die("unblock");
        if (signal(sig, strcmp(argv[3], "ignore") ? SIG_DFL : SIG_IGN) == SIG_ERR) die("disposition");
        if (ptrace(PTRACE_TRACEME, 0, NULL, NULL)) die("trace own child");
        execv(argv[5], argv + 5);
        die("exec");
    }
    int st;
    if (waitpid(child, &st, 0) != child) die("wait for exec");
    if (!WIFSTOPPED(st) || WSTOPSIG(st) != SIGTRAP) {
        fprintf(stderr, "REFUSED trigger: expected an exec SIGTRAP stop; wait status was %d\n", st);
        if (WIFSTOPPED(st)) {
            if (kill(child, SIGKILL)) die("stop unexpected traced child");
            if (waitpid(child, &st, 0) != child) die("reap unexpected traced child");
        }
        return 71;
    }
    if (ptrace(PTRACE_SETOPTIONS, child, NULL, PTRACE_O_TRACESYSGOOD | PTRACE_O_EXITKILL)) die("trace options");
    int forward = 0;
    bool sent = false;
    long stops = 0;
    for (;;) {
        int request = sent ? PTRACE_CONT : PTRACE_SYSCALL;
        if (ptrace(request, child, NULL, (void *)(long)forward)) die("advance child");
        if (waitpid(child, &st, 0) != child) die("wait for child");
        if (!WIFSTOPPED(st)) break;
        int stop = WSTOPSIG(st);
        forward = stop == (SIGTRAP | 0x80) ? 0 : stop;
        if (!sent && !forward) ++stops;
        if (!sent && !forward && (at ? stops == at : published(argv[1], argv[2]))) {
            if (kill(child, sig)) die("signal own stopped child");
            sent = true;
        }
    }
    fprintf(stderr, "WITNESS sent=%d raw=%d stops=%ld\n", sent, st, stops);
    if (!sent) {
        if (at) fprintf(stderr, "END trigger: child ended before numbered stop %ld (observed %ld)\n", at, stops);
        else fprintf(stderr, "END trigger: child ended before marker prefix '%s' appeared in '%s'\n", argv[2], argv[1]);
        return 72;
    }
    if (!WIFEXITED(st) && !WIFSIGNALED(st)) {
        fprintf(stderr, "END trigger: raw status %d is not an exit or signal after delivery\n", st);
        return 72;
    }
    fprintf(stderr, "END trigger: signal %d sent in %s mode; child raw wait status %d\n", sig, at ? "numbered" : "marker", st);
    return 0;
#endif
}
