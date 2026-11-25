# zona_models.mk
# Appends pinned PDK model sources and adds -DFUNCTIONAL when absent.

ZONA_MODELS_MK_DIR := $(strip $(dir $(lastword $(filter %/zona_models.mk %zona_models.mk,$(MAKEFILE_LIST)))))
ZONA_MODELS_MK_DIR := $(patsubst %/,%,$(ZONA_MODELS_MK_DIR))
ZONA_MODELS_DIR   := $(ZONA_MODELS_MK_DIR)/models

ZONA_MODEL_C2_SRC     := $(ZONA_MODELS_DIR)/RM_IHPSG13_2P_64x32_c2.v
ZONA_MODEL_CORE_SRC   := $(ZONA_MODELS_DIR)/RM_IHPSG13_2P_core_behavioral_ideal.v
ZONA_MODEL_SRCS       := $(ZONA_MODEL_C2_SRC) $(ZONA_MODEL_CORE_SRC)

# Append each exact path at most once, preserving any pre-existing order.
$(foreach _zs,$(ZONA_MODEL_SRCS),\
  $(if $(filter $(_zs),$(VERILOG_SOURCES)),,$(eval VERILOG_SOURCES += $(_zs))))

# Immediate assignments: each reads its own left-hand variable.
COMPILE_ARGS := $(if $(filter -DFUNCTIONAL,$(COMPILE_ARGS)),$(COMPILE_ARGS),$(COMPILE_ARGS) -DFUNCTIONAL)
COMPILE_ARGS := $(strip $(COMPILE_ARGS))
