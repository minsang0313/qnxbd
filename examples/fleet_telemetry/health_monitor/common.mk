ifndef QCONFIG
QCONFIG=qconfig.mk
endif
include $(QCONFIG)

define PINFO
PINFO DESCRIPTION=Watches agent_telemetry and restarts it on timeout
endef

INSTALLDIR=sbin
NAME=health_monitor

LIBS += sensor_bus

include $(MKFILES_ROOT)/qtargets.mk
