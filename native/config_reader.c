#include <stdio.h>
#include <stdlib.h>

typedef struct {
    char *name;
    int port;
} Config;

Config *find_config(const char *key);

int main(void) {
    Config *config = find_config("server");
    printf("Port: %d\n", config->port);
    return 0;
}
