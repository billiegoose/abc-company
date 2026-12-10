"""Reviewed software-only qualification adapters, selected by stable IDs."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from build_manifest import file_identity


class QualificationError(ValueError):
    pass


VGA_TARGETS = frozenset({
    'fpgatool/vga-480p-bars',
    'fpgatool/vga-600p-bars',
    'fpgatool/vga-720p-bars',
    'fpgatool/vga-1080p-bars',
})


NATIVE = {
    'vga-compiler-elaboration': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_vga_compiler.py', '-v']),
    'vga-pixel-clock-native': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_pixel_clock.py', '-v']),
    'vga-test-bars-native': (VGA_TARGETS, ['discover', '-s', 'tests', '-p', 'test_vga_test_bars.py', '-v']),
    'blink-native': ('fpgatool/blink', ['-v', 'test_peripheral_demos.BlinkTests']),
    'led-chaser-native': ('fpgatool/led-chaser', ['-v', 'test_peripheral_demos.ChaserTests']),
    'uart-echo-native': ('fpgatool/uart-echo', ['-v', 'test_peripheral_demos.UartEchoTests']),
    'mouse-demo-native': ('fpgatool/mouse-demo', ['-v', 'test_mouse_video.MouseVideoTests']),
    'kitchen-sink-native': ('fpgatool/kitchen-sink-monolithic',
     ['-v',
      'test_peripheral_demos.ChaserTests',
      'test_peripheral_demos.UartEchoTests',
      'test_mouse_video.MouseVideoTests',
      'test_vga_test_bars.VgaTestBarsTests',
      'test_pixel_clock.PixelClockTests']),
    'fault-reporter-native': ('fpgatool/fault-reporter-demo', ['-v', 'test_fault_reporter.FaultReporterTests']),
    'raster-runtime-font-native': ('raster-engine/runtime', ['fpga.test_runtime_font.RuntimeFontTests', 'fpga.test_font_ram_commit.FontRamCommitTests']),
    'raster-runtime-scene-native': ('raster-engine/runtime', ['fpga.test_scene_reload.ReloadAcknowledgementTests', 'fpga.test_scene_reload.SceneReloadTests', 'fpga.test_staged_rounded_assets.StagedRoundedAssetTests']),
}


NATIVE.update({'uart-font-legacy-binary-native': ('fpgatool/uart-font-binary',
                                    ['discover',
                                     '-s',
                                     'tests',
                                     '-p',
                                     'test_qualify_uart_legacy_binary.py',
                                     '-v']),
 'uart-font-legacy-aa-native': ('fpgatool/uart-font-aa',
                                ['discover', '-s', 'tests', '-p', 'test_qualify_uart_legacy_aa.py', '-v']),
 'uart-font-rfv2-native': ('fpgatool/uart-font-rfv2',
                           ['discover', '-s', 'tests', '-p', 'test_qualify_uart_rfv2.py', '-v']),
 'uart-font-rfv2-packed-native': ('fpgatool/uart-font-rfv2-packed',
                                  ['discover',
                                   '-s',
                                   'tests',
                                   '-p',
                                   'test_qualify_uart_rfv2_packed.py',
                                   '-v'])})


# Reviewed explicit method identities: changes to the selected suites require
# a corresponding review of this contract. Do not import hardware test modules
# in the host verifier (their native dependencies live in the pinned container).
NATIVE_METHODS = {
    'vga-compiler-elaboration': {'test_vga_compiler.VgaCompilerTests': ('test_all_pattern_consumers_elaborate',)},
    'vga-pixel-clock-native': {'test_pixel_clock.PixelClockTests': ('test_hardware_proven_1080p_ratios', 'test_720p_60hz_pixel_clock', 'test_other_integer_pixel_rates', 'test_invalid_input_frequencies', 'test_empty_chain_rejected', 'test_invalid_dividers_rejected', 'test_invalid_vco_rejected', 'test_stage_two_is_validated_against_stage_one_output', 'test_output_too_fast_rejected', 'test_phase_detector_too_fast_rejected')},
    'blink-native': {'test_peripheral_demos.BlinkTests': ('test_half_period_and_repeated_toggle', 'test_parameterized_periods')},
    'led-chaser-native': {'test_peripheral_demos.ChaserTests': ('test_led_switch_xor_and_direction_wrap',
                                           'test_speed_pause_and_scan_boundaries')},
    'uart-echo-native': {'test_peripheral_demos.UartEchoTests': ('test_serial_echo_production_divisor',)},
    'mouse-demo-native': {'test_mouse_video.MouseVideoTests': ('test_mouse_center_and_full_frame_clamping',
                                          'test_protocol_durations_scale_with_clock',
                                          'test_all_link_timeouts_transition_on_the_expected_clock',
                                          'test_cursor_reaches_1080p_coordinates_without_wrapped_ghosts',
                                          'test_cursor_center_reaches_every_corner',
                                          'test_cursor_pipeline_delays_rgb_and_sync_together')},
    'kitchen-sink-native': {'test_mouse_video.MouseVideoTests': ('test_mouse_center_and_full_frame_clamping',
                                          'test_protocol_durations_scale_with_clock',
                                          'test_all_link_timeouts_transition_on_the_expected_clock',
                                          'test_cursor_reaches_1080p_coordinates_without_wrapped_ghosts',
                                          'test_cursor_center_reaches_every_corner',
                                          'test_cursor_pipeline_delays_rgb_and_sync_together'),
     'test_peripheral_demos.ChaserTests': ('test_led_switch_xor_and_direction_wrap',
                                           'test_speed_pause_and_scan_boundaries'),
     'test_peripheral_demos.UartEchoTests': ('test_serial_echo_production_divisor',),
     'test_pixel_clock.PixelClockTests': ('test_hardware_proven_1080p_ratios',
                                          'test_720p_60hz_pixel_clock',
                                          'test_other_integer_pixel_rates',
                                          'test_invalid_input_frequencies',
                                          'test_empty_chain_rejected',
                                          'test_invalid_dividers_rejected',
                                          'test_invalid_vco_rejected',
                                          'test_stage_two_is_validated_against_stage_one_output',
                                          'test_output_too_fast_rejected',
                                          'test_phase_detector_too_fast_rejected'),
     'test_vga_test_bars.VgaTestBarsTests': ('test_seven_even_bars_in_color_order',
                                             'test_640_bar_boundaries_are_unchanged',
                                             'test_blanking_and_sync_passthrough',
                                             'test_marker_edges_and_center_x',
                                             'test_factories_do_not_share_dimensions',
                                             'test_invalid_geometry_rejected')},
    'fault-reporter-native': {'test_fault_reporter.FaultReporterTests': ('test_zero_is_a_write_and_back_to_back_writes_cannot_replace_it',
                                                'test_first_code_is_displayed_in_order_with_blanked_digit_boundaries')},
    'vga-test-bars-native': {
        'test_vga_test_bars.VgaTestBarsTests': (
            'test_seven_even_bars_in_color_order', 'test_640_bar_boundaries_are_unchanged',
            'test_blanking_and_sync_passthrough', 'test_marker_edges_and_center_x',
            'test_factories_do_not_share_dimensions', 'test_invalid_geometry_rejected'),
    },
    'raster-runtime-font-native': {
        'fpga.test_runtime_font.RuntimeFontTests': (
            'test_boot_and_relocated_font', 'test_invalid_candidate_does_not_overwrite_active_font'),
        'fpga.test_font_ram_commit.FontRamCommitTests': (
            'test_cold_boot_and_compatible_hot_replacement', 'test_incompatible_candidate_never_retires',
            'test_wrong_response_address_fails_closed', 'test_missing_response_fails_closed'),
    },
    'raster-runtime-scene-native': {
        'fpga.test_scene_reload.ReloadAcknowledgementTests': (
            'test_mailbox_waits_for_both_clients_and_counts_one_activation',),
        'fpga.test_scene_reload.SceneReloadTests': (
            'test_scene_length_mismatch_rejected_before_any_scene_writes', 'test_boot_selective_reload_and_preflight_failure'),
        'fpga.test_staged_rounded_assets.StagedRoundedAssetTests': (
            'test_single_flash_pass_and_maximum_length_vbi_commit', 'test_noop_and_bad_candidate_keep_old_scene',
            'test_ram_consumer_rejects_wrong_response_address_before_copy'),
    },
}


NATIVE_METHODS.update({'uart-font-legacy-binary-native': {'test_uart_rx.UartReceiverTests': ('test_back_to_back_bytes_without_extra_idle_bits',
                                                                       'test_repeated_bytes_and_all_bit_patterns',
                                                                       'test_false_start_and_bad_stop_are_rejected'),
                                    'test_uart_text_buffer.UartTextBufferTests': ('test_backspace_erases_bram_and_reuses_slot',
                                                                                  'test_delete_can_remove_newline_and_join_lines',
                                                                                  'test_repeated_backspaces_stop_at_empty',
                                                                                  'test_full_buffer_accepts_backspace_then_replacement',
                                                                                  'test_invalid_strobe_does_not_edit'),
                                    'test_uart_diagnostics.UartDiagnosticsTests': ('test_activity_decode_write_and_display',),
                                    'test_uart_utf8.GlyphMappingTests': ('test_ascii_is_unchanged_and_unicode_ids_are_sorted',
                                                                         'test_reference_edits_whole_glyphs'),
                                    'test_uart_utf8.UartUtf8DecoderTests': ('test_all_triangles_ascii_and_newline',
                                                                            'test_all_box_drawing_characters',
                                                                            'test_unsupported_unicode_and_recovery',
                                                                            'test_interrupted_and_malformed_sequences',
                                                                            'test_backspace_after_unicode',
                                                                            'test_invalid_strobe_does_not_consume_input'),
                                    'test_uart_font.UartFontTests': ('test_all_pair_advances_match_shared_kerning',
                                                                     'test_fixed_cells_and_unicode_mapping',
                                                                     'test_padded_entries_are_zero_and_dictionary_is_separate',
                                                                     'test_rejects_class_table_that_cannot_share_font',
                                                                     'test_rejects_overwriting_font_data'),
                                    'test_anana_rows.AnanaRowsTests': ('test_two_glyph_history_dominates_all_older_constraints',
                                                                       'test_negative_advance_counterexample_is_rejected',
                                                                       'test_each_row_matches_independent_column_data',
                                                                       'test_dictionary_and_cropped_storage_bounds',
                                                                       'test_two_word_fetch_reconstructs_every_dictionary_pattern',
                                                                       'test_independent_left_and_right_kerning_classes',
                                                                       'test_future_kerning_cannot_reach_emitted_prefix')},
 'uart-font-legacy-aa-native': {'test_uart_rx.UartReceiverTests': ('test_back_to_back_bytes_without_extra_idle_bits',
                                                                   'test_repeated_bytes_and_all_bit_patterns',
                                                                   'test_false_start_and_bad_stop_are_rejected'),
                                'test_uart_text_buffer.UartTextBufferTests': ('test_backspace_erases_bram_and_reuses_slot',
                                                                              'test_delete_can_remove_newline_and_join_lines',
                                                                              'test_repeated_backspaces_stop_at_empty',
                                                                              'test_full_buffer_accepts_backspace_then_replacement',
                                                                              'test_invalid_strobe_does_not_edit'),
                                'test_uart_diagnostics.UartDiagnosticsTests': ('test_activity_decode_write_and_display',),
                                'test_uart_utf8.GlyphMappingTests': ('test_ascii_is_unchanged_and_unicode_ids_are_sorted',
                                                                     'test_reference_edits_whole_glyphs'),
                                'test_uart_utf8.UartUtf8DecoderTests': ('test_all_triangles_ascii_and_newline',
                                                                        'test_all_box_drawing_characters',
                                                                        'test_unsupported_unicode_and_recovery',
                                                                        'test_interrupted_and_malformed_sequences',
                                                                        'test_backspace_after_unicode',
                                                                        'test_invalid_strobe_does_not_consume_input'),
                                'test_uart_font.UartFontTests': ('test_all_pair_advances_match_shared_kerning',
                                                                 'test_fixed_cells_and_unicode_mapping',
                                                                 'test_padded_entries_are_zero_and_dictionary_is_separate',
                                                                 'test_rejects_class_table_that_cannot_share_font',
                                                                 'test_rejects_overwriting_font_data'),
                                'test_anana_aa_rows.AnanaAARowsTests': ('test_two_glyph_history_dominates_all_older_constraints',
                                                                        'test_negative_advance_counterexample_is_rejected',
                                                                        'test_each_row_matches_independent_column_data',
                                                                        'test_dictionary_and_cropped_storage_bounds',
                                                                        'test_independent_left_and_right_kerning_classes',
                                                                        'test_future_kerning_cannot_reach_emitted_prefix')},
 'uart-font-rfv2-native': {'test_uart_rx.UartReceiverTests': ('test_back_to_back_bytes_without_extra_idle_bits',
                                                              'test_repeated_bytes_and_all_bit_patterns',
                                                              'test_false_start_and_bad_stop_are_rejected'),
                           'test_uart_text_buffer.UartTextBufferTests': ('test_backspace_erases_bram_and_reuses_slot',
                                                                         'test_delete_can_remove_newline_and_join_lines',
                                                                         'test_repeated_backspaces_stop_at_empty',
                                                                         'test_full_buffer_accepts_backspace_then_replacement',
                                                                         'test_invalid_strobe_does_not_edit'),
                           'test_uart_diagnostics.UartDiagnosticsTests': ('test_activity_decode_write_and_display',),
                           'test_uart_codepoints.UartCodepointTests': ('test_ascii_bmp_astral_and_edit_controls',
                                                                       'test_invalid_scalars_and_overlong_forms_are_rejected',
                                                                       'test_interrupted_sequence_recovers'),
                           'test_font_v2.FontV2Tests': ('test_all_glyph_rows_match_columns',
                                                        'test_unicode_pages_including_all_holes',
                                                        'test_every_kerning_pair_matches_independent_advances',
                                                        'test_pattern_and_unicode_fields_do_not_overlap',
                                                        'test_reference_image_one_block_capacity'),
                           'test_font_v2_loader.FontV2ImageTests': ('test_header_and_little_endian_payload',),
                           'test_font_v2_loader.FontV2LoaderTests': ('test_header_registers_payload_and_stalls',
                                                                     'test_font_specific_bases_and_unicode_pages_are_loaded',
                                                                     'test_page_selection_register_keeps_codepoint_and_directory_aligned',
                                                                     'test_blank_non_ascii_image_is_loadable',
                                                                     'test_all_eight_directory_slots_and_absent_pages',
                                                                     'test_invalid_headers_never_write_payload',
                                                                     'test_corrupt_or_truncated_payload_never_becomes_ready'),
                           'test_font_v2_live.LiveReloadTests': ('test_verified_copy_waits_for_blank_and_commits_config_together',
                                                                 'test_bad_preflight_preserves_old_bram_and_active_header',
                                                                 'test_missed_deadline_disables_partial_image_until_retry',
                                                                 'test_missing_filename_preserves_active_font_and_retries_on_reload',
                                                                 'test_wrong_file_type_or_size_is_rejected_before_bram_writes',
                                                                 'test_abort_upload_keeps_current_font_and_does_not_reload'),
                           'test_font_v2_renderer.GlyphReaderTests': ('test_glyphs_unicode_fallback_and_two_glyph_kerning',
                                                                      'test_every_reference_glyph_matches_independent_columns',
                                                                      'test_backpressure_newline_and_nonzero_start_origin',
                                                                      'test_stop_and_not_ready_discard_pending_rows_then_restart'),
                           'test_font_v2_renderer.SerialPageGlyphReaderTests': ('test_glyphs_unicode_fallback_and_two_glyph_kerning',
                                                                                'test_every_reference_glyph_matches_independent_columns',
                                                                                'test_backpressure_newline_and_nonzero_start_origin',
                                                                                'test_stop_and_not_ready_discard_pending_rows_then_restart',
                                                                                'test_registered_requests_preserve_kerning_across_mailbox_stalls',
                                                                                'test_five_clock_glyph_interval'),
                           'test_font_v2_row_address.FontV2RowAddressTests': ('test_every_glyph_and_scanline',
                                                                              'test_empty_crops_and_address_carry_boundaries',
                                                                              'test_mirror_rows_for_every_height',
                                                                              'test_pipeline_keeps_result_fields_aligned',
                                                                              'test_capture_holds_all_fields_through_publication_stalls'),
                           'test_font_v2_notdef_reference.NotdefReferenceTests': ('test_missing_characters_share_notdef_ink_and_advance',
                                                                                  'test_backspace_removes_unknown_unicode_without_erasing_previous_glyph',
                                                                                  'test_controls_preserve_line_breaks_and_spacing_history'),
                           'test_font_v2_mapping.SerialPageTests': ('test_all_eight_pages_missing_pages_and_held_results',
                                                                    'test_requests_every_five_clocks_and_disabled_slots')},
 'uart-font-rfv2-packed-native': {'test_uart_rx.UartReceiverTests': ('test_back_to_back_bytes_without_extra_idle_bits',
                                                                     'test_repeated_bytes_and_all_bit_patterns',
                                                                     'test_false_start_and_bad_stop_are_rejected'),
                                  'test_uart_text_buffer.UartTextBufferTests': ('test_backspace_erases_bram_and_reuses_slot',
                                                                                'test_delete_can_remove_newline_and_join_lines',
                                                                                'test_repeated_backspaces_stop_at_empty',
                                                                                'test_full_buffer_accepts_backspace_then_replacement',
                                                                                'test_invalid_strobe_does_not_edit'),
                                  'test_uart_diagnostics.UartDiagnosticsTests': ('test_activity_decode_write_and_display',),
                                  'test_uart_codepoints.UartCodepointTests': ('test_ascii_bmp_astral_and_edit_controls',
                                                                              'test_invalid_scalars_and_overlong_forms_are_rejected',
                                                                              'test_interrupted_sequence_recovers'),
                                  'test_font_v2.FontV2Tests': ('test_all_glyph_rows_match_columns',
                                                               'test_unicode_pages_including_all_holes',
                                                               'test_every_kerning_pair_matches_independent_advances',
                                                               'test_pattern_and_unicode_fields_do_not_overlap',
                                                               'test_reference_image_one_block_capacity'),
                                  'test_font_v2_loader.FontV2ImageTests': ('test_header_and_little_endian_payload',),
                                  'test_font_v2_loader.FontV2LoaderTests': ('test_header_registers_payload_and_stalls',
                                                                            'test_font_specific_bases_and_unicode_pages_are_loaded',
                                                                            'test_page_selection_register_keeps_codepoint_and_directory_aligned',
                                                                            'test_blank_non_ascii_image_is_loadable',
                                                                            'test_all_eight_directory_slots_and_absent_pages',
                                                                            'test_invalid_headers_never_write_payload',
                                                                            'test_corrupt_or_truncated_payload_never_becomes_ready'),
                                  'test_font_v2_live.LiveReloadTests': ('test_verified_copy_waits_for_blank_and_commits_config_together',
                                                                        'test_bad_preflight_preserves_old_bram_and_active_header',
                                                                        'test_missed_deadline_disables_partial_image_until_retry',
                                                                        'test_missing_filename_preserves_active_font_and_retries_on_reload',
                                                                        'test_wrong_file_type_or_size_is_rejected_before_bram_writes',
                                                                        'test_abort_upload_keeps_current_font_and_does_not_reload'),
                                  'test_font_v2_renderer.GlyphReaderTests': ('test_glyphs_unicode_fallback_and_two_glyph_kerning',
                                                                             'test_every_reference_glyph_matches_independent_columns',
                                                                             'test_backpressure_newline_and_nonzero_start_origin',
                                                                             'test_stop_and_not_ready_discard_pending_rows_then_restart'),
                                  'test_font_v2_renderer.SerialPageGlyphReaderTests': ('test_glyphs_unicode_fallback_and_two_glyph_kerning',
                                                                                       'test_every_reference_glyph_matches_independent_columns',
                                                                                       'test_backpressure_newline_and_nonzero_start_origin',
                                                                                       'test_stop_and_not_ready_discard_pending_rows_then_restart',
                                                                                       'test_registered_requests_preserve_kerning_across_mailbox_stalls',
                                                                                       'test_five_clock_glyph_interval'),
                                  'test_font_v2_row_address.FontV2RowAddressTests': ('test_every_glyph_and_scanline',
                                                                                     'test_empty_crops_and_address_carry_boundaries',
                                                                                     'test_mirror_rows_for_every_height',
                                                                                     'test_pipeline_keeps_result_fields_aligned',
                                                                                     'test_capture_holds_all_fields_through_publication_stalls'),
                                  'test_font_v2_notdef_reference.NotdefReferenceTests': ('test_missing_characters_share_notdef_ink_and_advance',
                                                                                         'test_backspace_removes_unknown_unicode_without_erasing_previous_glyph',
                                                                                         'test_controls_preserve_line_breaks_and_spacing_history'),
                                  'test_font_v2_mapping.SerialPageTests': ('test_all_eight_pages_missing_pages_and_held_results',
                                                                           'test_requests_every_five_clocks_and_disabled_slots'),
                                  'test_font_v2_repack.PackedReloadTests': ('test_boot_and_reload_repack_before_ready',
                                                                            'test_unsupported_preflight_preserves_live_font',
                                                                            'test_conversion_deadline_blocks_publication_until_retry')}})


FLASH_TARGETS = frozenset('fpgatool/flash-'+mode for mode in ('spi-read','dspi-read','qspi-read','spi-write','qspi-write'))
NATIVE['flash-compiler-elaboration'] = (FLASH_TARGETS, ['-v', 'test_flash_demo_compiler.FlashDemoCompilerTests', 'test_qspi_pad_binding.QspiPadBindingTests'])
NATIVE_METHODS['flash-compiler-elaboration'] = {
    'test_flash_demo_compiler.FlashDemoCompilerTests': ('test_flash_demos_and_filename_reader_consumers_elaborate',),
    'test_qspi_pad_binding.QspiPadBindingTests': ('test_rewrites_every_reader_at_any_hierarchy_depth',),
}
for mode in ('spi','dspi','qspi'):
    check = 'flash-'+mode+'-read-native'
    cls = 'test_flash_transport_qualification.FlashTransportTests'
    NATIVE[check] = ('fpgatool/flash-'+mode+'-read', ['-v', cls, 'test_flash_transport_qualification.FlashDiagnosticTests'])
    NATIVE_METHODS[check] = {cls: ('test_spi_read','test_dspi_read','test_qspi_read','test_spi_write','test_qspi_write','test_qspi_rejected_wren'), 'test_flash_transport_qualification.FlashDiagnosticTests': ('test_snapshot_serial_frame',)}
for mode in ('spi','qspi'):
    check = 'flash-'+mode+'-write-native'
    cls = 'test_flash_write_demos.FlashWriteDemoTests'
    transport = 'test_flash_transport_qualification.FlashTransportTests'
    NATIVE[check] = ('fpgatool/flash-'+mode+'-write', ['-v', cls, transport, 'test_flash_transport_qualification.FlashDiagnosticTests'])
    NATIVE_METHODS[check] = {cls: ('test_boot_save_and_error_paths','test_qualification_stimulus_is_exact_idle_and_one_shot'), transport: ('test_spi_read','test_dspi_read','test_qspi_read','test_spi_write','test_qspi_write','test_qspi_rejected_wren'), 'test_flash_transport_qualification.FlashDiagnosticTests': ('test_snapshot_serial_frame',)}


def native_ids(check):
    return {cls+'.'+method for cls, methods in NATIVE_METHODS[check].items() for method in methods}


def native_target_matches(recipe, check):
    target, _ = NATIVE[check]
    return recipe.id == target if isinstance(target, str) else recipe.id in target


def native_invocation(tool, recipe, check):
    target, names = NATIVE[check]
    require(native_target_matches(recipe, check), f'{check} is not registered for {recipe.id}')
    root = tool.ROOT
    if recipe.owner == 'fpgatool':
        return [str(root/'test.sh'), *names], root
    raster = root.parent.parent/'projects/raster-engine'
    argv = [sys.executable, str(raster/'scripts/test.py'), '--hardware']
    for name in names:
        argv.extend(['--native-test', name])
    return argv, raster


def normalized_argv(tool, argv):
    return [str(arg).replace(str(tool.ROOT.parent.parent), '${WORKSPACE}') for arg in argv]


def execute(argv, cwd, log):
    env = dict(os.environ)
    env.pop('FPGATOOL_FONT_RELOAD_CAPTURE', None)
    env.pop('FPGATOOL_CAPTURE_JTAG_VCD', None)
    env.pop('FPGATOOL_SIM_UART_FILE', None)
    env.pop('FPGATOOL_SIM_UART_BAUD', None)
    with log.open('x') as stream:
        subprocess.run(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)
    return log.read_text(errors='replace')


def require(condition, message):
    if not condition:
        raise QualificationError(message)


def successful_transcript(text):
    require(not re.search(r'(?im)^\s*(?:FAILED\b|FAIL:|ERROR:|FATAL:|Traceback \(most recent call last\))', text),
            'failure transcript cannot qualify')


def unittest_evidence(text, expected):
    """Require every registered test to finish exactly once in verbose output.

    unittest writes the header before calling a test; diagnostics may therefore
    intervene between the ellipsis and the standalone completion marker.
    """
    successful_transcript(text)
    completed = set()
    pending = None
    summary = False
    final = False
    for line in text.splitlines():
        header = re.match(r'^(test_\w+) \(([\w.]+)\) \.\.\.(.*)$', line)
        if header:
            method, identity, tail = header.groups()
            require(not summary and pending is None and identity.rsplit('.',1)[-1] == method and identity in expected and identity not in completed,
                    'unexpected, duplicate or incomplete native test identity')
            pending = identity
            if tail.strip() == 'ok':
                completed.add(pending); pending = None
            elif re.match(r'^\s*(?:FAIL|ERROR|skipped|expected failure|unexpected success)\b', tail):
                raise QualificationError('native test did not pass')
            continue
        if line.strip() == 'ok':
            require(not summary and pending is not None, 'unmatched native completion marker')
            completed.add(pending); pending = None
            continue
        count = re.match(r'^Ran (\d+) tests? in ', line)
        if count:
            require(not summary and pending is None and completed == expected and int(count[1]) == len(expected), 'incomplete native suite or inconsistent test count')
            summary = True
            continue
        if re.match(r'^OK(?:\s|$)', line):
            require(summary and not final and line.strip() == 'OK', 'invalid native test verdict')
            final = True
        elif re.match(r'^test_\w+ \(', line) or re.match(r'^\s*\.\.\. (?:FAIL|ERROR|skipped|expected failure|unexpected success)', line):
            raise QualificationError('incomplete or unsuccessful native result')
    require(bool(expected) and summary and final and completed == expected and pending is None, 'missing successful complete native suite evidence')
    return {'tests': len(completed)}


def scene_metrics(text):
    successful_transcript(text)
    matches = re.findall(r'^PASS: unchanged digest control, four actual replacements, (\d+) verified ordered asset writes including boot, (\d+) exact admitted frames, (\d+) black frames, (\d+) verified active pixels, no faults$', text, re.M)
    font = 'PASS: unchanged font: 1024 cold writes, one publication, zero post-boot active/staging writes'
    require(len(matches) == 1 and text.splitlines().count(font) == 1, 'missing exact scene/font HDL assertions')
    writes, frames, black, pixels = map(int, matches[0])
    require(writes > 0 and frames >= 21 and black <= 2 and pixels == (frames+black)*1920*1080, 'incomplete exact HDL metrics')
    return dict(writes=writes, frames=frames, black_frames=black, pixels=pixels)


def capture_metrics(directory):
    from PIL import Image, ImageChops
    with Image.open(directory/'frame.png') as stimulated, Image.open(directory/'control/frame.png') as blank:
        frame, control = stimulated.convert('RGB'), blank.convert('RGB')
        require(frame.size == control.size == (1920,1080), 'incorrect HDL frame dimensions')
        difference = ImageChops.difference(frame, control)
        changed = sum(n for n, color in difference.getcolors(maxcolors=1920*1080) if color != (0,0,0))
        return {'size': list(frame.size), 'colors': len(frame.getcolors(maxcolors=1920*1080) or []), 'blank_colors': len(control.getcolors(maxcolors=1920*1080) or []), 'changed_pixels': changed}


def validate_evidence(tool, recipe, check, directory, row, verify_file, *, build=None):
    """Validate the same mandatory evidence at execution and every reuse."""
    import math
    from recipes import relative_path
    require(isinstance(row, dict) and {'kind', 'log', 'argv'} <= row.keys(), 'incomplete behavioral adapter evidence')
    require(isinstance(row['argv'], list) and bool(row['argv']) and all(isinstance(x,str) and x for x in row['argv']), 'missing behavioral invocation')
    log = verify_file(directory, row['log'])
    require(log == directory/(check+'.log'), 'wrong behavioral log identity')
    text = log.read_text(errors='replace')
    successful_transcript(text)
    common = {'kind','log','argv','status'}
    if (check, recipe.id) in {('kitchen-sink-composed', 'fpgatool/kitchen-sink-composed'), ('user-io-linked', 'fpgatool/led-chaser')}:
        from nix_targets import machine_behavior
        require(row['kind'] == 'nix-hdl' and set(row)-common == {'proof'}, 'invalid composed behavior schema')
        require(row['argv'] == ['nix', 'verify-retained-composed-behavior' if check == 'kitchen-sink-composed' else 'verify-retained-user-io-behavior'] and row['proof'] == machine_behavior(tool, recipe, build) and json.loads(text) == row['proof'], 'composed behavioral evidence differs')
    elif check in NATIVE and native_target_matches(recipe, check):
        require(row['kind'] == 'native' and set(row) - common == {'tests'}, 'incomplete native evidence schema')
        argv, _ = native_invocation(tool, recipe, check)
        require(row['argv'] == normalized_argv(tool, argv), 'native invocation differs from registered suite')
        require(type(row['tests']) is int and row['tests'] == unittest_evidence(text, native_ids(check))['tests'], 'native test count differs from transcript')
    elif check == 'raster-runtime-exact-hdl' and recipe.id == 'raster-engine/runtime':
        keys = {'writes','frames','black_frames','pixels'}
        require(row['kind'] == 'hdl' and set(row)-common == keys|{'evidence_root','verifier_log'}, 'incomplete exact HDL evidence schema')
        metrics = scene_metrics(text)
        require(all(type(row[k]) is int and row[k] == metrics[k] for k in keys), 'exact HDL metrics differ from transcript')
        root = tool.BUILD_ROOT/relative_path(row['evidence_root'])
        require(root == tool.BUILD_ROOT/'basys3'/(directory.name+'_hdl'), 'wrong HDL evidence root')
        verifier = verify_file(root,row['verifier_log'])
        require(verifier == root/'reload-cycle.log' and scene_metrics(verifier.read_text(errors='replace')) == metrics, 'HDL verifier transcript differs')
    elif check == 'uart-text-hdl-capture' and recipe.id == 'fpgatool/uart-text-capture' and recipe.backend == 'fpgatool-hdl':
        require(row['kind'] == 'hdl' and set(row)-common == {'assertion','capture','evidence'}, 'incomplete capture HDL evidence schema')
        require(row['assertion'] == 'four complete frames, final frame differs from no-UART control; not exact text comparison', 'incorrect HDL capture assertion')
        require(isinstance(row['evidence'],list) and len(row['evidence']) == 5, 'missing HDL capture artifacts')
        paths = {verify_file(directory, artifact).relative_to(directory).as_posix() for artifact in row['evidence']}
        require(paths == {'capture.json','frame.png','pixel-check.json','control/frame.png','control/capture.json'}, 'incorrect HDL capture artifacts')
        capture = json.loads((directory/'capture.json').read_text())
        control = json.loads((directory/'control/capture.json').read_text())
        for c in (capture,control):
            require(c.get('backend') == 'hdl' and all(type(c.get(k)) is int and c[k] == v for k,v in {'frames':4,'width':1920,'height':1080}.items()) and type(c.get('elapsed_seconds')) in (int,float) and math.isfinite(c['elapsed_seconds']) and c['elapsed_seconds'] > 0, 'incomplete HDL capture metrics')
        require(capture == row['capture'] and len(re.findall(r'^Captured 4 frame\(s\): ',text,re.M)) == 2, 'capture metrics or execution transcript differ')
        pixels = json.loads((directory/'pixel-check.json').read_text())
        actual = capture_metrics(directory)
        require(pixels == actual and actual['colors'] >= 2 and actual['blank_colors'] == 1 and 0 < actual['changed_pixels'] <= 1920*1080, 'capture pixel evidence differs or lacks visible stimulus')
    else:
        raise QualificationError(f'unsupported behavioral check: {recipe.id}/{check}')


def run_check(tool, recipe, check, directory, *, build=None):
    root = tool.ROOT
    workspace = root.parent.parent
    raster = workspace/'projects/raster-engine'
    log = directory/(check+'.log')
    if (check, recipe.id) in {('kitchen-sink-composed', 'fpgatool/kitchen-sink-composed'), ('user-io-linked', 'fpgatool/led-chaser')}:
        from nix_targets import machine_behavior
        proof = machine_behavior(tool, recipe, build)
        with log.open('x') as stream:
            json.dump(proof, stream, sort_keys=True)
            stream.write('\n')
        argv = ['nix', 'verify-retained-composed-behavior' if check == 'kitchen-sink-composed' else 'verify-retained-user-io-behavior']
        result = {'kind':'nix-hdl', 'proof':proof}
    elif check in NATIVE:
        argv, cwd = native_invocation(tool, recipe, check)
        result = {'kind': 'native', **unittest_evidence(execute(argv, cwd, log), native_ids(check))}
    elif check == 'raster-runtime-exact-hdl' and recipe.id == 'raster-engine/runtime':
        name = directory.name + '_hdl'
        argv = [sys.executable, str(raster/'scripts/verify_runtime_scene_reload.py'), name]
        text = execute(argv, raster, log)
        metrics = scene_metrics(text)
        evidence = tool.BUILD_ROOT/'basys3'/name
        if not evidence.is_dir() or not (evidence/'reload-cycle.log').is_file():
            raise QualificationError('missing retained HDL verifier output')
        result = {'kind': 'hdl', **metrics,
                  'evidence_root': evidence.relative_to(tool.BUILD_ROOT).as_posix(), 'verifier_log': file_identity(evidence/'reload-cycle.log', evidence)}
    elif check == 'uart-text-hdl-capture' and recipe.id == 'fpgatool/uart-text-capture' and recipe.backend == 'fpgatool-hdl':
        argv = [str(root/'.venv/bin/python'), str(Path(__file__).resolve()), '--uart-capture', str(directory)]
        execute(argv, root, log)
        capture = json.loads((directory/'capture.json').read_text())
        image = directory/'frame.png'
        control = json.loads((directory/'control/capture.json').read_text())
        if any(control.get(k) != capture.get(k) for k in ('backend', 'frames', 'width', 'height')):
            raise QualificationError('incomplete no-UART HDL control capture')
        pixels = json.loads((directory/'pixel-check.json').read_text())
        if capture.get('backend') != 'hdl' or capture.get('frames') != 4 or (capture.get('width'), capture.get('height')) != (1920, 1080):
            raise QualificationError('missing complete 1080p HDL capture')
        if pixels['size'] != [1920, 1080] or pixels['colors'] < 2 or pixels['blank_colors'] != 1 or pixels['changed_pixels'] <= 0:
            raise QualificationError('no visible pattern in capture')
        result = {'kind': 'hdl', 'assertion': 'four complete frames, final frame differs from no-UART control; not exact text comparison',
                  'capture': capture, 'evidence': [file_identity(p, directory) for p in (directory/'capture.json', image, directory/'pixel-check.json', directory/'control/frame.png', directory/'control/capture.json')]}
    else:
        raise QualificationError(f'unsupported behavioral check: {recipe.id}/{check}')
    result['argv'] = normalized_argv(tool, argv)
    result['log'] = file_identity(log, directory)
    return result


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--uart-capture':
        raise SystemExit('internal UART capture adapter only')
    from argparse import Namespace
    import fpgatool as tool
    from recipes import discover_recipes
    from simulation import compiled
    recipe = discover_recipes().resolve('fpgatool/uart-text-capture')
    args = Namespace(source=str(recipe.entry), no_open=True, frames=4, cycles=100_000_000,
                     uart_file=str(recipe.qualification.fixtures[0]), uart_baud=115200, screenshot=None)
    with compiled.operation() as admission:
        binary = compiled.build(recipe.entry, compiled.pinned_pipelinec(), admission=admission)
        compiled.launch(binary, args, Path(sys.argv[2]), admission=admission)
        control = Namespace(**vars(args))
        control.uart_file = None
        compiled.launch(binary, control, Path(sys.argv[2])/'control', admission=admission)

    directory = Path(sys.argv[2])
    (directory/'pixel-check.json').write_text(json.dumps(capture_metrics(directory)))
