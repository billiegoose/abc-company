# pyright: reportInvalidTypeForm=none
"""Resident USER2 scan adapter. Only the fixed trusted port [3] may use it."""
from pypeline import *
from anana_i.channels import request_t, response_t, payload_t
from anana_i.crossbar import attestation_t


@struct
class ingress_t(NamedTuple):
    request: request_t
    valid: uint1_t
    control: request_t
    control_valid: uint1_t
    response_ready: uint1_t
    payload_ready: uint1_t
    attest: attestation_t


# Wire field offsets, independent of the compiler's record packing order.
_REQUEST = [('version',8),('transaction',8),('opcode',8),('selector',8),
            ('destination',64),('endpoint_incarnation',32),('domain',64),
            ('name_length',8),('name',256),('object',128),('offset',32),('length',16),
            ('subject_application',32),('subject_incarnation',32),('rights',16),
            ('conditions',8),('lifetime',8),('session',32),('control',8),('reserved',256)]
_RESPONSE = [('version',8),('transaction',8),('status',8),('reserved',8),('domain',64),
             ('length',16),('epoch',32),('reserved_tail',112)]


def _fields(record, wire, fields, pack=False):
    offset = 0
    lines = []
    for field, width in fields:
        wire_part = f'{wire}({offset+width-1} downto {offset})'
        # VHDL reserved identifier 'reserved' is not reserved, but 'object'
        # and 'session' are ordinary field identifiers in generated RTL.
        if pack:
            lines.append(f'{wire_part} <= std_logic_vector({record}.{field});')
        else:
            lines.append(f'{record}.{field} <= unsigned({wire_part});')
        offset += width
    return '\n'.join(lines)


# Scan-domain state is changed only at DRCK (CAPTURE/SHIFT) or UPDATE; the TAP
# guarantees the latter occurs after DRCK stops. Only the two toggle signals
# cross freely between independent clock domains. Both associated 1280-bit
# mailboxes are held until the far side acknowledges via a two-flop synchronizer.
_VHDL = '''
component BSCANE2 is
  generic (JTAG_CHAIN : integer := 1);
  port (CAPTURE, DRCK, RESET, RUNTEST, SEL, SHIFT, TCK, TDI, TMS, UPDATE : out std_logic;
        TDO : in std_logic);
end component;
constant BITS : integer := 1280;
constant MAGIC : std_logic_vector(31 downto 0) := x"314a4e41";
subtype cell_t is std_logic_vector(BITS-1 downto 0);
subtype request_bits is std_logic_vector(1023 downto 0);
signal capture, drck, sel, shift, tdi, update, tap_reset : std_logic;
signal scan : cell_t := (others => '0');
signal scan_count : integer range 0 to BITS+1 := BITS+1;
signal credit : std_logic := '0';
signal incoming, outgoing : cell_t := (others => '0');
signal req, req_meta, req_sync, ack, ack_meta, ack_sync : std_logic := '0';
attribute ASYNC_REG : string;
attribute ASYNC_REG of req_meta, req_sync, ack_meta, ack_sync : signal is "TRUE";
-- Link state: 0 idle, 1 offering ABI request, 2 admitted/draining, 3 complete.
signal state : integer range 0 to 3 := 0;
signal generation : unsigned(63 downto 0) := (others => '0');
signal saved, cancel_wire : request_bits := (others => '0');
signal cancel_pending, discard_result, broken : std_logic := '0';
signal response_bits, terminal_bits : std_logic_vector(255 downto 0) := (others => '0');
signal used : integer range 0 to 8191 := 0;
type result_ram_t is array(0 to 8191) of std_logic_vector(7 downto 0);
signal result_ram : result_ram_t;
signal read_data : std_logic_vector(7 downto 0);
signal read_addr : integer range 0 to 8191 := 0;
signal page : cell_t := (others => '0');
signal page_left, page_index : integer range 0 to 128 := 0;
signal fetching, read_primed : std_logic := '0';
begin
bscan : BSCANE2 generic map (JTAG_CHAIN => 2)
  port map (CAPTURE => capture, DRCK => drck, RESET => tap_reset, RUNTEST => open,
            SEL => sel, SHIFT => shift, TCK => open, TDI => tdi, TMS => open,
            UPDATE => update, TDO => scan(0));
process(drck, reset) begin
  if reset(0) = '1' then
    ack_meta <= '0'; ack_sync <= '0'; scan <= (others => '0');
    scan_count <= BITS+1; credit <= '0';
  elsif rising_edge(drck) then
    ack_meta <= ack; ack_sync <= ack_meta;
    if capture = '1' and sel = '1' then
      scan_count <= 0; credit <= '0'; scan <= (others => '0');
      if ack_sync = req then
        scan <= outgoing; credit <= '1';
      end if;
    elsif shift = '1' and sel = '1' then
      scan <= tdi & scan(BITS-1 downto 1);
      if scan_count < BITS+1 then scan_count <= scan_count+1; end if;
    end if;
  end if;
end process;
process(update, reset) begin
  if reset(0) = '1' then
    incoming <= (others => '0'); req <= '0';
  elsif rising_edge(update) then
    if sel = '1' and tap_reset = '0' and credit = '1' and scan_count = BITS
       and ack_sync = req and scan /= (scan'range => '0') then
      incoming <= scan; req <= not req;
    end if;
  end if;
end process;
-- No system-side ready signal depends on a scan clock, mailbox, or host poll.
-- Always reserve the entire result RAM before offering a request to the fabric.
return_output.valid(0) <= '1' when state = 1 and reset(0) = '0' else '0';
return_output.control_valid(0) <= cancel_pending when state = 2 and reset(0) = '0' else '0';
return_output.payload_ready(0) <= '1' when state = 2 and reset(0) = '0' else '0';
return_output.response_ready(0) <= '1' when state = 2 and reset(0) = '0' else '0';
return_output.attest.source <= to_unsigned(769,64);
return_output.attest.endpoint <= to_unsigned(1,32);
return_output.attest.domain <= domain;
-- Cancellation is synthesized exclusively from the saved ordinary request.
cancel_wire <= (1023 downto 192 => '0') & saved(191 downto 32) & x"0040" & saved(15 downto 0);
process(clk) begin
  if rising_edge(clk) then
    if state = 2 and payload_valid(0) = '1' and used < 8191 and reset(0) = '0' then
      result_ram(used) <= std_logic_vector(payload.data);
    end if;
    if fetching = '1' then read_data <= result_ram(read_addr); end if;
  end if;
end process;
process(clk, reset)
  variable reply : cell_t;
  variable kind, result : integer range 0 to 255;
  variable serial : unsigned(63 downto 0);
  variable arg, amount : integer range 0 to 65535;
  variable b : request_bits;
  variable allowed : boolean;
begin
  if reset(0) = '1' then
    req_meta <= '0'; req_sync <= '0'; ack <= '0'; outgoing <= (others => '0');
    state <= 0; generation <= (others => '0'); saved <= (others => '0');
    cancel_pending <= '0'; discard_result <= '0'; used <= 0; broken <= '0';
    terminal_bits <= (others => '0'); fetching <= '0'; page_left <= 0;
    read_primed <= '0'; read_addr <= 0; page_index <= 0; page <= (others => '0');
  elsif rising_edge(clk) then
    req_meta <= req; req_sync <= req_meta;
    if state = 1 and request_ready(0) = '1' then state <= 2; end if;
    if state = 2 and cancel_pending = '1' and cancel_ready(0) = '1' then cancel_pending <= '0'; end if;
    if state = 2 and payload_valid(0) = '1' then
      if used = 8191 then broken <= '1'; else used <= used+1; end if;
    end if;
    if state = 2 and response_valid(0) = '1' then
      if response.length /= to_unsigned(used,16) or response.transaction /= unsigned(saved(15 downto 8))
         or response.domain /= domain then broken <= '1'; end if;
      terminal_bits <= response_bits;
      if discard_result = '1' then state <= 0; else state <= 3; end if;
      cancel_pending <= '0';
    end if;
    if fetching = '1' then
      if read_primed = '0' then
        read_primed <= '1';
        if page_left > 1 then read_addr <= read_addr+1; end if;
      else
        reply := page;
        reply(256+8*page_index+7 downto 256+8*page_index) := read_data;
        page <= reply;
        if page_left = 1 then
          outgoing <= reply; ack <= req_sync; fetching <= '0';
        else
          page_left <= page_left-1; page_index <= page_index+1;
          if page_left > 2 then read_addr <= read_addr+1; end if;
        end if;
      end if;
    elsif req_sync /= ack then
      reply := (others => '0'); reply(31 downto 0) := MAGIC;
      reply(39 downto 32) := incoming(39 downto 32);
      reply(127 downto 64) := incoming(127 downto 64);
      reply(191 downto 128) := std_logic_vector(domain);
      reply(207 downto 192) := incoming(207 downto 192);
      reply(255 downto 224) := incoming(255 downto 224);
      kind := to_integer(unsigned(incoming(39 downto 32)));
      serial := unsigned(incoming(127 downto 64));
      arg := to_integer(unsigned(incoming(207 downto 192)));
      b := incoming(1279 downto 256); result := 0; amount := 0;
      allowed := ((b(23 downto 16) = x"01" or b(23 downto 16) = x"02" or
                   b(23 downto 16) = x"03" or b(23 downto 16) = x"04") and b(95 downto 32) = x"0000000000000201") or
                 ((b(23 downto 16) = x"10" or b(23 downto 16) = x"11") and b(95 downto 32) = x"0000000000000501");
      if incoming(31 downto 0) /= MAGIC or incoming(63 downto 40) /= x"000000" or
         incoming(223 downto 208) /= x"0000" or incoming(255 downto 224) = x"00000000" or
         kind < 1 or kind > 7 or (kind /= 2 and b /= (b'range => '0')) or
         (kind /= 5 and arg /= 0) then result := 3;
      elsif kind = 1 then
        if serial /= 0 or unsigned(incoming(191 downto 128)) /= 0 then result := 3;
        else
          amount := 12; reply(319 downto 256) := std_logic_vector(generation);
          reply(327 downto 320) := std_logic_vector(to_unsigned(state,8));
          reply(328) := mounted(0); reply(329) := broken;
          reply(351 downto 336) := std_logic_vector(fault);
        end if;
      elsif serial = 0 or unsigned(incoming(191 downto 128)) /= domain then result := 2;
      elsif broken = '1' or fault /= 0 then result := 6;
      elsif kind = 2 then
        if not allowed then result := 4;
        elsif unsigned(b(191 downto 128)) /= domain then result := 2;
        elsif serial <= generation then result := 2;
        elsif state /= 0 then result := 1;
        elsif mounted(0) = '0' then result := 5;
        else
          generation <= serial; saved <= b; used <= 0; discard_result <= '0'; state <= 1;
        end if;
      elsif serial /= generation or state = 0 then result := 2;
      elsif kind = 3 or kind = 7 then
        if kind = 7 then discard_result <= '1'; end if;
        if state = 1 and request_ready(0) = '0' then
          -- Unadmitted offer may not be withdrawn. Follow admission with cancel.
          cancel_pending <= '1';
        elsif state = 2 and response_valid(0) = '0' then cancel_pending <= '1';
        elsif state = 1 then cancel_pending <= '1';
        end if;
        if kind = 7 and (state = 3 or (state = 2 and response_valid(0) = '1')) then state <= 0; end if;
      elsif state /= 3 then result := 1;
      elsif kind = 4 then amount := 32; reply(511 downto 256) := terminal_bits;
      elsif kind = 6 then state <= 0;
      elsif kind = 5 then
        if terminal_bits(23 downto 16) /= x"00" or arg >= used then result := 7;
        else
          amount := used-arg; if amount > 128 then amount := 128; end if;
          reply(223 downto 208) := std_logic_vector(to_unsigned(amount,16));
          page <= reply; page_left <= amount; page_index <= 0; read_addr <= arg;
          read_primed <= '0'; fetching <= '1';
        end if;
      end if;
      if kind /= 5 or amount = 0 then
        reply(47 downto 40) := std_logic_vector(to_unsigned(result,8));
        reply(223 downto 208) := std_logic_vector(to_unsigned(amount,16));
        outgoing <= reply; ack <= req_sync;
      end if;
    end if;
  end if;
end process;
''' + '\n' + _fields('return_output.request','saved',_REQUEST) + '\n' + _fields('return_output.control','cancel_wire',_REQUEST) + '\n' + _fields('response','response_bits',_RESPONSE,True)


@hw_func
def resident_jtag(reset: uint1_t, domain: uint64_t, mounted: uint1_t, fault: uint16_t,
                  request_ready: uint1_t, cancel_ready: uint1_t, response_valid: uint1_t,
                  response: response_t, payload_valid: uint1_t, payload: payload_t) -> ingress_t:
    vhdl(_VHDL)
