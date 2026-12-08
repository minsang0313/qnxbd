#include <stdio.h>
#include <stdlib.h>

#include "sensor_bus.h"

int main(void)
{
    sensor_bus_t *bus = sensor_bus_open();
    if (bus == NULL) {
        return EXIT_FAILURE;
    }
    sensor_sample_t sample = sensor_bus_read(bus);
    printf("health_monitor: rpm=%d\n", sample.rpm);
    sensor_bus_close(bus);
    return EXIT_SUCCESS;
}
