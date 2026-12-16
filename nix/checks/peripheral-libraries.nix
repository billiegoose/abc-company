{ pkgs, packages }:
let
  source = (import ../lib/sources.nix { inherit (pkgs) lib; }).select {
    root = ../..; name = "peripheral-library-test-source";
    files = [
      "hardware/python/hardware/__init__.py" "hardware/python/hardware/buttons.py"
      "hardware/python/hardware/blink.py" "hardware/python/hardware/led_chaser.py"
      "hardware/python/hardware/uart_rx.py" "hardware/python/hardware/uart_tx.py"
      "hardware/python/hardware/uart_mailbox.py" "tools/fpgatool/tests/reference/uart.py"
      "tools/fpgatool/tests/test_button_library.py" "tools/fpgatool/tests/test_peripheral_demos.py"
      "tools/fpgatool/tests/test_uart_mailbox_equivalence.py" "tools/fpgatool/tests/uart_serial_fixture.py"
    ];
  };
in pkgs.runCommand "fpga-peripheral-libraries-check" {
  nativeBuildInputs = [ packages.pipelinec-simulation-environment ];
} ''
  export HOME="$TMPDIR"
  export PYPELINEC_CACHE_DIR="$TMPDIR/cache"
  export PYPELINE_SIM_SOFT_OPS=none
  export PYTHONDONTWRITEBYTECODE=1
  mkdir -p "$PYPELINEC_CACHE_DIR" "$out"
  cd ${source}/tools/fpgatool/tests
  pipelinec-python -m unittest -v test_button_library.ButtonLibrary test_peripheral_demos.BlinkTests test_uart_mailbox_equivalence.MailboxEquivalence > "$out/tests.log" 2>&1 || { cat "$out/tests.log"; exit 1; }
  cat "$out/tests.log"
''
