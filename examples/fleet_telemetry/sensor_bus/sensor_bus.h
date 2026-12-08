#ifndef SENSOR_BUS_H
#define SENSOR_BUS_H

typedef struct sensor_bus sensor_bus_t;

typedef struct {
    int rpm;
    double temperature_c;
} sensor_sample_t;

sensor_bus_t *sensor_bus_open(void);
sensor_sample_t sensor_bus_read(sensor_bus_t *bus);
void sensor_bus_close(sensor_bus_t *bus);

#endif
