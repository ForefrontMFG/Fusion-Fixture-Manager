import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from fm import jawmath as jm  # noqa: E402
from fm import library  # noqa: E402


class JawMathTests(unittest.TestCase):
    def test_jaw_seats_need_both_sides(self):
        keys = ['FM_Center', 'FM_JawSeat_A1', 'FM_JawSeat_A2', 'FM_JawSeat_B1', 'FM_JawSeat_B2',
                'FM_JawSeat_C1', 'Master:1/FM_JawSeat_inner_1', 'Master:1/FM_JawSeat_inner_2']
        seats = jm.jaw_seats(keys)
        self.assertEqual(sorted(seats), ['A', 'B', 'INNER'])  # C has only side 1
        self.assertEqual(seats['A'], {1: 'FM_JawSeat_A1', 2: 'FM_JawSeat_A2'})

    def test_jaw_seats_any_count(self):
        chuck = ['FM_JawSeat_A{}'.format(n) for n in range(1, 7)]
        seats = jm.jaw_seats(chuck + ['FM_JawSeat_B1', 'FM_JawSeat_B2', 'FM_JawSeat_B4'])
        self.assertEqual(sorted(seats), ['A'])  # B skips seat 3
        self.assertEqual(jm.seat_list(seats['A']), chuck)
        self.assertEqual(jm.jaw_seats(chuck + ['FM_JawSeat_A10']), {})  # 7..9 missing: rejected
        self.assertEqual(jm.jaw_seats(['FM_JawSeat_A1']), {})

    def test_chuck_main_seat_and_counts(self):
        chuck = ['FM_Center', 'FM_BaseTop', 'FM_JawSeat_A1', 'FM_ZP_96']
        self.assertEqual(jm.main_seats(chuck), {'A': 'FM_JawSeat_A1'})
        self.assertEqual(jm.suggest_kind(chuck), jm.KIND_CHUCK)
        self.assertEqual(jm.validate(jm.KIND_CHUCK, chuck), [])
        self.assertEqual(len(jm.validate(jm.KIND_CHUCK, ['FM_JawSeat_A1'])), 1)  # no FM_Center
        self.assertEqual(jm.suggest_kind(chuck + ['FM_JawSeat_A2']), jm.KIND_VISE)  # a full seat set
        self.assertEqual([round(math.degrees(a)) for a in jm.jaw_angles(3)], [0, 120, 240])
        self.assertEqual([round(math.degrees(a)) for a in jm.jaw_angles(2)], [0, 180])
        with self.assertRaises(ValueError):
            jm.jaw_angles(1)
        self.assertEqual(jm.parse_jaw_counts('6, 2;3 3 x 1'), [2, 3, 6])

    def test_suggest_and_validate(self):
        vise = ['FM_Center', 'FM_BaseTop', 'FM_JawSeat_A1', 'FM_JawSeat_A2']
        jaw = ['FM_Bolt', 'FM_Grip', 'FM_GripRev']
        self.assertEqual(jm.suggest_kind(vise), jm.KIND_VISE)
        self.assertEqual(jm.suggest_kind(jaw), jm.KIND_HARD_JAW)
        self.assertEqual(jm.suggest_kind(['FM_Mount']), jm.KIND_FIXTURE)
        self.assertEqual(jm.validate(jm.KIND_VISE, vise), [])
        self.assertEqual(len(jm.validate(jm.KIND_VISE, ['FM_JawSeat_A1'])), 2)
        self.assertEqual(jm.validate(jm.KIND_HARD_JAW, jaw), [])
        self.assertEqual(len(jm.validate(jm.KIND_SOFT_JAW, ['FM_Bolt'])), 1)
        self.assertTrue(jm.is_reversible(jaw))
        self.assertFalse(jm.is_reversible(jaw[:2]))

    def test_ksc3_example(self):
        # Seat 60 mm from center, grip face 12 mm in front of the bolt, 50 mm stock:
        # the jaw slides 60 - 25 - 12 = 23 mm toward the center.
        self.assertAlmostEqual(jm.slide_to_center_gap(6.0, jm.grip_in_seat_x([1.2, 0, 2.5], False), 2.5), 2.3)
        # Reversed: the back face (FM_GripRev at -8 mm) turns to face the center at +8 mm.
        self.assertAlmostEqual(jm.grip_in_seat_x([-0.8, 0, 0], True), 0.8)
        self.assertAlmostEqual(jm.slide_to_center_gap(6.0, 0.8, 2.5), 2.7)

    def test_forward_ignores_bolt_rotation(self):
        # Grip straight ahead of the bolt: no turn needed.
        self.assertAlmostEqual(jm.forward_angle([1.45, 0, 2.4]), 0.0)
        # KSC jaw whose FM_Bolt X runs along the jaw: grip 18.27 mm off to the side.
        fwd = jm.forward_angle([0.0, 1.827, 2.5])
        self.assertAlmostEqual(fwd, math.pi / 2)
        g = jm.seated([0.0, 1.827, 2.5], fwd, False)
        self.assertAlmostEqual(g[0], 1.827)
        self.assertAlmostEqual(g[1], 0.0)
        self.assertAlmostEqual(g[2], 2.5)
        # Reversed: the same jaw turned a further 180 deg; its grip face now faces the center
        # from the other side of the bolt.
        r = jm.seated([0.0, -1.089, 2.498], fwd, True)
        self.assertAlmostEqual(r[0], 1.089)
        self.assertAlmostEqual(r[1], 0.0)
        # No grip offset at all: fall back to the bolt's own X axis.
        self.assertEqual(jm.forward_angle([0, 0, 1]), 0.0)

    def test_grip_for_seat(self):
        # Chuck: FM_Grip / FM_GripRev on the chuck face, ...2 and ...3 on jaw steps 1 and 2.
        chuck = dict(jm.seat_options(jm.KIND_CHUCK))
        self.assertEqual(list(chuck), ['Chuck face', 'Jaw step 1', 'Jaw step 2'])
        self.assertEqual(jm.grip_for(False, chuck['Chuck face']), 'FM_Grip')
        self.assertEqual(jm.grip_for(True, chuck['Chuck face']), 'FM_GripRev')
        self.assertEqual(jm.grip_for(True, chuck['Jaw step 1']), 'FM_GripRev2')
        self.assertEqual(jm.grip_for(True, chuck['Jaw step 2']), 'FM_GripRev3')
        # Vise: unchanged.
        self.assertEqual(list(dict(jm.seat_options(jm.KIND_VISE))), ['Jaw step', 'Top of jaw base'])
        self.assertEqual(jm.grip_for(True, jm.SEAT_BASE_TOP), 'FM_GripRev')  # X from the grip, Z from FM_BaseTop
        self.assertEqual(jm.jaw_grips(['FM_Bolt', 'FM_GripRev3', 'FM_Grip', 'FM_GripRev2', 'FM_GripRev']),
                         ['FM_Grip', 'FM_GripRev', 'FM_GripRev2', 'FM_GripRev3'])

    def test_wrap_and_mount_offsets(self):
        self.assertAlmostEqual(jm.wrap(3 * math.pi / 2), -math.pi / 2)
        self.assertAlmostEqual(jm.wrap(-math.pi), math.pi)
        # Grip X already points into the part: plain half-width on X.
        self.assertEqual(jm.mount_offset_exprs('FM_GripWidth / 2', 0.0), ('FM_GripWidth / 2', None))
        self.assertEqual(jm.mount_offset_exprs('FM_GripWidth / 2', math.pi), ('-(FM_GripWidth / 2)', None))
        # Grip X turned 90 deg away from into-the-part: the half-width goes on Y.
        x, y = jm.mount_offset_exprs('FM_GripWidth / 2', math.pi / 2)
        self.assertIsNone(x)
        self.assertEqual(y, '(FM_GripWidth / 2) * 1.000000000')

    def test_plate_receivers_and_studs(self):
        plate = ['FM_PlateMount', 'FM_WCS', 'FM_ZP_Center_96', 'FM_ZP_Center_52',
                 'FM_ZP_A_52', 'FM_ZP_B_52']
        pos = jm.plate_positions(plate)
        self.assertEqual(list(pos), ['A', 'B', 'Center'])
        self.assertEqual(pos['Center'], {'96': 'FM_ZP_Center_96', '52': 'FM_ZP_Center_52'})
        self.assertEqual(jm.suggest_kind(plate), jm.KIND_PLATE)
        self.assertEqual(jm.validate(jm.KIND_PLATE, plate), [])
        self.assertEqual(len(jm.validate(jm.KIND_PLATE, ['FM_ZP_A_52'])), 2)  # no FM_WCS / mount
        # A vise with both stud patterns; studs aren't mistaken for receivers.
        vise = ['FM_Center', 'FM_JawSeat_A1', 'FM_JawSeat_A2', 'FM_ZP_96', 'FM_ZP_52']
        self.assertEqual(jm.plate_positions(vise), {})
        self.assertEqual(jm.stud_patterns(vise), {'52': 'FM_ZP_52', '96': 'FM_ZP_96'})
        self.assertEqual(jm.suggest_kind(vise), jm.KIND_VISE)
        self.assertEqual(jm.plate_choices(pos, jm.stud_patterns(vise)),
                         [('A', '52'), ('B', '52'), ('Center', '96'), ('Center', '52')])
        # A vise with only the 96 pattern can't use the 52-only positions.
        self.assertEqual(jm.plate_choices(pos, {'96': 'FM_ZP_96'}), [('Center', '96')])

    def test_setup_station_from_name(self):
        for name, want in (('Op 1', 'OP1'), ('OP2 Finish', 'OP2'), ('op-2', 'OP2'), ('Op_1 Rough', 'OP1'),
                           ('Op 3', 'OP3'), ('OP3 Chamfer', 'OP3'), ('Op 4', 'OP4'), ('op-9 Deburr', 'OP9'),
                           ('Op 0', None), ('Cut Soft Jaws', None), ('Op 12', None), ('Setup1', None),
                           ('Shop 1', None)):
            self.assertEqual(jm.setup_station(name), want, name)

    def test_parse_clamp_range(self):
        self.assertEqual([round(v, 4) for v in jm.parse_clamp_range('8.3-78')], [0.83, 7.8])
        self.assertEqual([round(v, 4) for v in jm.parse_clamp_range(' 30 to 120 mm ')], [3.0, 12.0])
        self.assertEqual([round(v, 4) for v in jm.parse_clamp_range('.5-3 in')], [1.27, 7.62])
        self.assertEqual([round(v, 4) for v in jm.parse_clamp_range('1-2"')], [2.54, 5.08])
        self.assertIsNone(jm.parse_clamp_range('  '))
        for bad in ('78', '78-8.3', 'A 8.3-78', '8.3-78 ft'):
            with self.assertRaises(ValueError, msg=bad):
                jm.parse_clamp_range(bad)
        self.assertEqual(jm.format_clamp_range(jm.parse_clamp_range('8.3-78')), '8.3-78')

    def test_clamp_problem(self):
        jaw = {'name': 'Vasto OD', 'clamp_range_cm': {'normal': [3.0, 12.0], 'reversed': [6.0, 15.0]}}
        self.assertIsNone(jm.clamp_problem(jaw, False, 8.89))
        self.assertIsNone(jm.clamp_problem(jaw, False, 12.0))  # the ends count
        self.assertIn('130 mm is outside the normal clamping range', jm.clamp_problem(jaw, False, 13.0))
        self.assertIsNone(jm.clamp_problem(jaw, True, 13.0))
        self.assertIn('reversed', jm.clamp_problem(jaw, True, 5.0))
        # No range registered (or none for that orientation): nothing to check.
        self.assertIsNone(jm.clamp_problem({'name': 'x'}, False, 99.0))
        self.assertIsNone(jm.clamp_problem({'clamp_range_cm': {'normal': [3.0, 12.0]}}, True, 99.0))

    def test_clamp_range_per_vise(self):
        long_v = {'urn': 'urn:190', 'name': 'KSC3 80-190'}
        short_v = {'urn': 'urn:125', 'name': 'KSC3 80-125'}
        other = {'urn': 'urn:x', 'name': 'Other'}
        jaw = {'name': 'Grip jaw', 'clamp_range_cm': {
            'normal': [0.5, 10.0],
            'by_vise': {'urn:190': {'normal': [0.0, 19.0], 'reversed': [6.0, 25.0]},
                        'urn:125': {'normal': [0.0, 12.5]}}}}
        self.assertEqual(jm.clamp_range(jaw, False, 'urn:190'), ([0.0, 19.0], True))
        self.assertEqual(jm.clamp_range(jaw, False, 'urn:x'), ([0.5, 10.0], False))    # any vise
        self.assertEqual(jm.clamp_range(jaw, True, 'urn:125'), (None, False))          # nothing reversed
        self.assertIsNone(jm.clamp_problem(jaw, False, 15.0, long_v))
        problem = jm.clamp_problem(jaw, False, 15.0, short_v)
        self.assertIn('KSC3 80-125 + Grip jaw', problem)
        self.assertIn('(0-125 mm)', problem)
        self.assertIn('outside the normal clamping range of Grip jaw (5-100', jm.clamp_problem(jaw, False, 15.0, other))
        self.assertIsNone(jm.clamp_problem(jaw, True, 99.0, short_v))

    def test_offsets_follow_the_vise_not_the_grip_axes(self):
        half = math.pi / 2
        # Hand-rigged jaw (FM_Grip X along the face, part at +Y): no turn, either orientation.
        self.assertAlmostEqual(jm.offset_turn(half, False), 0.0)
        self.assertAlmostEqual(abs(jm.offset_turn(-half, True)), 0.0)
        # Rigged jaw (FM_Grip X into the part): X along the face becomes the joint's -Y.
        turn = jm.offset_turn(0.0, False)
        x, y = jm.offsets_in_joint(1.0, 0.0, turn)
        self.assertAlmostEqual(x, 0.0)
        self.assertAlmostEqual(y, -1.0)
        # Y (toward the part) becomes the joint's X, the direction the auto centering uses.
        x, y = jm.offsets_in_joint(0.0, 1.0, turn)
        self.assertAlmostEqual(x, 1.0)
        self.assertAlmostEqual(y, 0.0)
        # Reading back turns the other way.
        back = jm.offsets_in_joint(*jm.offsets_in_joint(2.0, 3.0, turn), -turn)
        self.assertAlmostEqual(back[0], 2.0)
        self.assertAlmostEqual(back[1], 3.0)

    def test_station_names(self):
        self.assertEqual(jm.station_names(3), ['OP1', 'OP2', 'OP3'])
        self.assertEqual(jm.station_names(5.0), ['OP1', 'OP2', 'OP3', 'OP4', 'OP5'])
        # Clamped to 1..MAX_STATIONS; junk falls back to the default.
        self.assertEqual(jm.station_names(0), ['OP1'])
        self.assertEqual(len(jm.station_names(40)), jm.MAX_STATIONS)
        self.assertEqual(len(jm.station_names(None)), jm.DEFAULT_STATIONS)
        # A station that already has a stack is never dropped by a lower count.
        self.assertEqual(jm.station_names(2, ['OP1', 'OP4']), ['OP1', 'OP2', 'OP3', 'OP4'])

    def test_grip_width_follows_rotation(self):
        # StockY runs across the jaws with no rotation (the shop's convention).
        self.assertAlmostEqual(jm.grip_width(5.0, 3.0, 0.0), 3.0)
        self.assertAlmostEqual(jm.grip_width(5.0, 3.0, math.pi / 2), 5.0)
        self.assertAlmostEqual(jm.grip_width(5.0, 3.0, math.pi), 3.0)

    def test_stock_width_expr(self):
        self.assertEqual(jm.stock_width_expr(0.0), 'StockY')
        self.assertEqual(jm.stock_width_expr(math.pi), 'StockY')
        self.assertEqual(jm.stock_width_expr(math.pi / 2), 'StockX')
        self.assertEqual(jm.stock_width_expr(-math.pi / 2), 'StockX')
        self.assertEqual(jm.stock_width_expr(math.radians(30)), '0.866025404 * StockY + 0.500000000 * StockX')

    def test_mm_expr(self):
        self.assertEqual(jm.mm_expr(4.8, 'FM_GripWidth', 2), '48.0000 mm - FM_GripWidth / 2')
        self.assertEqual(jm.mm_expr(1.25, 'FM_GripWidth'), '12.5000 mm - FM_GripWidth')
        self.assertEqual(jm.mm_expr(-0.5), '-5.0000 mm')

    def test_blank_is_stale(self):
        entry = {'urn': 'u1', 'source': {'version_at_register': 2}}
        self.assertTrue(jm.blank_is_stale({'urn': 'u1', 'blank_version': 1}, entry))
        self.assertFalse(jm.blank_is_stale({'urn': 'u1', 'blank_version': 2}, entry))
        self.assertFalse(jm.blank_is_stale({'urn': 'u2', 'blank_version': 1}, entry))  # other blank
        self.assertFalse(jm.blank_is_stale({'urn': 'u1'}, entry))  # made before versions were recorded
        self.assertFalse(jm.blank_is_stale({}, entry))


class LibraryKindTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.lib = library.FixtureLibrary(os.path.join(self.dir.name, 'lib.json'))

    def tearDown(self):
        self.dir.cleanup()

    def test_jaws_for_matches_interface(self):
        lib = self.lib
        lib.upsert('v', 'KSC3', extra={'kind': 'vise', 'jaw_interface': 'KSC3-80'})
        lib.upsert('h', 'Hard', extra={'kind': 'hard_jaw', 'jaw_interface': 'ksc3-80 '})
        lib.upsert('s', 'Soft', extra={'kind': 'soft_jaw', 'jaw_interface': 'KSC3-80',
                                       'cut_opening_cm': 4.0})
        lib.upsert('k', 'Kurt jaw', extra={'kind': 'hard_jaw', 'jaw_interface': 'Kurt 6'})
        lib.upsert('f', 'Plate', mount_points=['FM_Mount'])
        self.assertEqual([e['urn'] for e in lib.jaws_for(lib.get('v'))], ['h', 's'])
        self.assertEqual(sorted(e['urn'] for e in lib.mountables()), ['f', 'v'])

    def test_extra_none_removes_field(self):
        self.lib.upsert('x', 'X', extra={'kind': 'vise', 'clamping': 'fixed_jaw'})
        self.lib.upsert('x', 'X', extra={'kind': 'fixture', 'clamping': None})
        self.assertNotIn('clamping', self.lib.get('x'))
        self.assertIn('Kind: fixture', library.describe(self.lib.get('x')))



class LooseGroupsTest(unittest.TestCase):
    @staticmethod
    def pieces(**locked):
        return {k.replace('__', '+'): {'locked': v, 'bodies': k != 'Fix'} for k, v in locked.items()}

    def test_loose_pieces_inside_a_locked_component(self):
        # Outer component grounded, nothing inside it is: each loose piece is reported.
        p = self.pieces(Fix=True, Fix__Base=False, Fix__Clamp=False)
        self.assertEqual(jm.loose_groups(p, []), ['Fix+Base', 'Fix+Clamp'])
        # A rigid group holds them to each other, not to the file: one to lock.
        group = [('Fix+Base', 'Fix+Clamp', False)]
        self.assertEqual(len(jm.loose_groups(p, group)), 1)
        # Base grounded, the clamp follows through the group.
        p = self.pieces(Fix=True, Fix__Base=True, Fix__Clamp=False)
        self.assertEqual(jm.loose_groups(p, group), [])
        self.assertEqual(jm.loose_groups(p, []), ['Fix+Clamp'])

    def test_locked_inside_a_loose_component_locks_the_outer_one(self):
        p = self.pieces(Fix=False, Fix__Base=True)
        self.assertEqual(jm.loose_groups(p, []), ['Fix'])

    def test_loose_inside_loose_lists_both(self):
        p = self.pieces(Fix=False, Fix__Base=False)
        self.assertEqual(jm.loose_groups(p, []), ['Fix+Base', 'Fix'])
        self.assertFalse(p['Fix']['locked'])     # the caller's data is left alone

    def test_jointed_base_is_the_one_to_lock(self):
        p = self.pieces(Clamp=False, Base=False)
        self.assertEqual(jm.loose_groups(p, [('Clamp', 'Base', True)]), ['Base'])
        self.assertEqual(jm.loose_groups(p, [('Clamp', 'Base', True), ('Base', '', True)]), [])

    def test_empty_components_are_ignored(self):
        self.assertEqual(jm.loose_groups({'Fix': {'locked': False, 'bodies': False}}, []), [])

    def test_link_into_a_linked_file_counts_for_the_file(self):
        p = self.pieces(Vise=False)
        self.assertEqual(jm.loose_groups(p, [('Vise+Body', '', False)]), [])


if __name__ == '__main__':
    unittest.main()
