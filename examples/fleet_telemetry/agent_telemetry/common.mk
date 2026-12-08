ifndef QCONFIG
QCONFIG=qconfig.mk
endif
include $(QCONFIG)

define PINFO
PINFO DESCRIPTION=Publishes sensor samples over the vehicle bus
endef

INSTALLDIR=sbin
NAME=agent_telemetry

# The sensor API lives in the sensor_bus project next door.
LIBS += sensor_bus -lm

include $(MKFILES_ROOT)/qtargets.mk
