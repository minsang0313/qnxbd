ifndef QCONFIG
QCONFIG=qconfig.mk
endif
include $(QCONFIG)

define PINFO
PINFO DESCRIPTION=Vehicle sensor bus access library
endef

INSTALLDIR=usr/lib
NAME=sensor_bus

include $(MKFILES_ROOT)/qtargets.mk
