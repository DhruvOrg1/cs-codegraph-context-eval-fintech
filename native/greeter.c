#include <stdio.h>
#include <string.h>

void greet(const char *name) {
    char buffer[16];
    strcpy(buffer, name);
    printf("Welcome, %s\n", buffer);
}

int main(int argc, char **argv) {
    greet(argv[1]);
    return 0;
}
