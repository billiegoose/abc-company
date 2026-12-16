# Logical ownership/reference specification, not an implemented generated-clock
# adapter. The platform evaluator currently admits only its physical oscillator.
{
  owner = "platform";
  oscillator = { domain = "sys_clk"; rateHz = 100000000; pad = "oscillator"; };
  generated.pixel = {
    source = "sys_clk";
    rateHz = 148500000;
    stages = [
      { multiply = 27; inputDivide = 4; outputDivide = 5; outputHz = 135000000; }
      { multiply = 11; inputDivide = 2; outputDivide = 5; outputHz = 148500000; }
    ];
    lockRelease = { asynchronousAssert = true; synchronousReleaseEdges = 2; };
    status = "requires-generated-clock-integration";
  };
}
