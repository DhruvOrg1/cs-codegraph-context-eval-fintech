#include <stdint.h>
#include <string.h>

#define MAX_PAYLOAD 256

void parse_packet(const uint8_t *packet, size_t packet_len) {
    uint8_t payload[MAX_PAYLOAD];
    uint16_t length = (packet[0] << 8) | packet[1];
    memcpy(payload, packet + 2, length);
    (void)packet_len;
}
