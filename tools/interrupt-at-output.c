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
#include <sys/ptrace.h>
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

int main(int argc, char **argv) {
    if (argc < 6 || (strcmp(argv[3], "default") && strcmp(argv[3], "ignore"))) return 64;
    const int sig = atoi(argv[4]);
    if (sig != SIGINT && sig != SIGHUP) return 64;
    if (published(argv[1], argv[2])) return 65;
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
    if (!WIFSTOPPED(st) || WSTOPSIG(st) != SIGTRAP) return 71;
    if (ptrace(PTRACE_SETOPTIONS, child, NULL, PTRACE_O_TRACESYSGOOD | PTRACE_O_EXITKILL)) die("trace options");
    int forward = 0;
    bool sent = false;
    long stops = 0;
    const char *control = getenv("INTERRUPT_AT_STOP");
    const long at = control ? atol(control) : 0;
    if (control && at < 1) return 64;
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
    return sent && (WIFEXITED(st) || WIFSIGNALED(st)) ? 0 : 72;
}
