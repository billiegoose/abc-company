# FPGA recipe intent, not a build or authorization interface.
{ lib, ... }:
let
  inherit (lib) mkOption types;
  text = types.nonEmptyStr;
  token = types.strMatching "[a-z][a-z0-9]*(-[a-z0-9]+)*";
  id = types.strMatching "[a-z][a-z0-9]*(-[a-z0-9]+)*(/[a-z][a-z0-9]*(-[a-z0-9]+)*)+";
  positive = types.ints.between 1 2147483647;
  enum = types.enum;
  # Lists are atomic: implicit concatenation would make order significant.
  list = type: types.uniq (types.listOf type);
  required = type: mkOption { inherit type; };
  optional = type: mkOption { type = types.nullOr type; default = null; };
  defaulted = type: default: mkOption { inherit type default; };
  record = options: types.submodule { inherit options; };
  operation = record {
    kind = required (enum [ "flash-write" "flash-erase" ]);
    start = required types.ints.unsigned;
    length = required positive;
    effect = required text;
  };
  physicalTest = record {
    id = required token;
    kind = required (enum [ "automated" "manual" "vga" ]);
    instructions = required text;
    expected = required text;
    assertion = optional token;
    destructive = required types.bool;
    operations = optional (list operation);
  };
in {
  options = {
    schema = defaulted (enum [ 1 ]) 1;
    id = required id;
    aliases = optional (list (types.either token id));
    kind = required (enum [ "board" "simulation" ]);
    board = required token;
    backend = required (enum [ "fpgatool-openxc7" "fpgatool-vivado" "fpgatool-hdl" "fpgatool-python" ]);
    design = required (record {
      inputs = required (list text);
      entry = optional text;
      machine = optional token;
      prepare = optional (record {
        script = required text;
        generated_entry = required text;
      });
    });
    implementation = optional (record {
      synthesis = required (enum [ "auto-pipelined" "explicit-registers" ]);
      bitstream = required (types.strMatching "[A-Za-z0-9][A-Za-z0-9_-]*");
      route = optional (record { seed = required positive; timing_ripup = optional types.bool; timing_weight = optional positive; });
      transforms = optional (list (enum [ "pad-bram-data-lanes" "normalize-xc7" "buffer-bram-inputs" ]));
      timing_model = optional (enum [ "pinned-default" "rfv2-corrected" ]);
      verify = optional (enum [ "parity-registers" "parity-auto" ]);
      fixed_elaboration = optional types.bool;
      buffer_parity = optional types.bool;
      padding = optional (record {
        names = required (list text);
        marked_names = optional (list text);
        count = required positive;
      });
    });
    acceptance = optional (record {
      max_hold_violations = defaulted (enum [ 0 ]) 0;
      require_device_id = defaulted (enum [ true ]) true;
      clocks = required (types.attrsOf (types.addCheck types.number (mhz: mhz > 0 && mhz <= 1000000)));
      clock_free = optional types.bool;
      checks = optional (list (enum [ "flash-pins" "standard-pins" "memory-pins" "raster-run-lanes" "raster-scene-lanes" "raster-demand-lanes" "entrant-wide-memory" "entrant-split-memory" "bram-transform-projection" "bram-transform-retention" ]));
    });
    qualification = required (record {
      checks = required (list token);
      fixtures = optional (list text);
      references = optional (list text);
    });
    physical = optional (record { tests = required (list physicalTest); });
  };
}
