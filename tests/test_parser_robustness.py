# Copyright (c) 2026 Sunny Arelli
# Author: Sunny Arelli
# SPDX-License-Identifier: Apache-2.0

"""Real log and TLE files are imperfect: a cut-off last line, line noise, binary receiver
output, a truncated download. The parsers must skip the damaged part and keep the rest."""

import os
import tempfile
import unittest

from ephemo6g import field

try:
    import sgp4  # noqa: F401
    HAVE_SGP4 = True
except ImportError:
    HAVE_SGP4 = False

if HAVE_SGP4:
    from ephemo6g.tle import load_tle


def nmea(body, stamp=None):
    x = 0
    for ch in body[1:]:
        x ^= ord(ch)
    return f"{body}*{x:02X}" + (f",{stamp}" if stamp else "")


def gsv(prn, el, az, cn, stamp):
    return nmea(f"$GPGSV,1,1,01,{prn},{el},{az},{cn},1", stamp)


class NmeaRobustnessTest(unittest.TestCase):
    def test_wrong_or_missing_checksum_is_skipped(self):
        good = gsv("03", 36, 56, 36, 1000)
        body, _, tail = good.partition("*")
        wrong = f"{body}*{(int(tail[:2], 16) ^ 1):02X},{1000}"
        flipped = good.replace(",36,56,", ",37,56,")             # a corrupted digit, old checksum
        lines = [good, wrong, flipped, body + "*", body + "*Z1", gsv("04", 20, 90, 30, 1000)]
        log = field.parse_gsv(lines)
        self.assertEqual(sorted(log.sat), ["G03", "G04"])
        self.assertEqual(float(log.el[list(log.sat).index("G03")]), 36.0)

    def test_cut_off_last_line_does_not_stop_the_log(self):
        lines = [gsv("03", 36, 56, 36, 1000), gsv("04", 20, 90, 30, 2000)]
        lines.append(lines[-1][:17])                             # the logger stopped mid-line
        log = field.parse_gsv(lines)
        self.assertEqual(list(log.t), [1.0, 2.0])

    def test_unparsable_fields_skip_the_whole_sentence(self):
        lines = [gsv("03", 36, 56, 36, 1000),
                 nmea("$GPGSV,1,1,02,05,30,10,40,06,3O,20,41,1", 2000),   # letter O in an elevation
                 gsv("07", 45, 270, 38, 3000)]
        log = field.parse_gsv(lines)
        self.assertEqual(list(log.sat), ["G03", "G07"])           # neither G05 nor G06 from that sentence

    def test_bad_time_or_stamp_is_skipped(self):
        lines = [nmea("$GNRMC,061500.00,A,0,N,0,E,0,,210521,,,D,V"),
                 nmea("$GNRMC,06xx00.00,A,0,N,0,E,0,,210521,,,D,V"),  # unreadable: keep the last good time
                 nmea("$GPGSV,1,1,01,08,50,100,35,1"),
                 nmea("$GPGSV,1,1,01,09,50,100,35,1", "notanumber")]
        log = field.parse_gsv(lines, day_start_unix=0.0)
        self.assertEqual(list(log.sat), ["G08"])
        self.assertEqual(list(log.t), [6 * 3600 + 15 * 60])

    def test_binary_receiver_output_is_ignored(self):
        lines = ["$=?\ufffdAo*%\ufffd\ufffdN\ufffdA\x05\x01", "\x00\xb5b\x01\x07", gsv("03", 36, 56, 36, 1000)]
        self.assertEqual(list(field.parse_gsv(lines).sat), ["G03"])

    def test_nothing_usable_still_raises(self):
        with self.assertRaises(ValueError):
            field.parse_gsv(["$GPGSV,1,1,01,03,36,56,36,1*00,1000", "garbage"])


def tle_line(text):
    """Pad to 68 columns and append the modulo-10 checksum."""
    text = text.ljust(68)[:68]
    return text + str(sum(int(c) if c.isdigit() else c == "-" for c in text) % 10)


ISS_1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  38792-4 0  999"
ISS_2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.5010347220248"


def sat(norad):
    n = f"{norad:05d}"
    return tle_line("1 " + n + ISS_1[7:]), tle_line("2 " + n + ISS_2[7:])


@unittest.skipUnless(HAVE_SGP4, "sgp4 not installed")
class TleRobustnessTest(unittest.TestCase):
    def load(self, lines):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "test.tle")
            with open(path, "w") as f:
                f.write("\n".join(lines) + "\n")
            return load_tle(path)

    def test_checksum_helper_matches_a_published_tle(self):
        self.assertEqual(tle_line(ISS_1), ISS_1 + "1")
        self.assertEqual(tle_line(ISS_2), ISS_2 + "2")

    def test_two_and_three_line_records_mix(self):
        a, b = sat(10001), sat(10002)
        got = self.load(["SAT A", *a, *b])
        self.assertEqual(sorted(got), [10001, 10002])
        self.assertEqual(got[10001][0], "SAT A")
        self.assertEqual(got[10002][0], "")

    def test_truncated_download_keeps_complete_records(self):
        a, b = sat(10001), sat(10002)
        self.assertEqual(sorted(self.load(["SAT A", *a, "SAT B", b[0]])), [10001])
        self.assertEqual(sorted(self.load(["SAT A", *a, "SAT B"])), [10001])

    def test_stray_line_does_not_shift_later_records(self):
        a, b, c = sat(10001), sat(10002), sat(10003)
        got = self.load(["SAT A", *a, "### mirror notice ###", "SAT B", *b, "SAT C", *c])
        self.assertEqual(sorted(got), [10001, 10002, 10003])
        self.assertEqual([got[k][0] for k in sorted(got)], ["SAT A", "SAT B", "SAT C"])

    def test_corrupted_or_mismatched_record_is_skipped(self):
        a, b, c = sat(10001), sat(10002), sat(10003)
        corrupt = b[1][:20] + ("9" if b[1][20] != "9" else "8") + b[1][21:]   # checksum no longer matches
        mismatched = (c[0], sat(10004)[1])                                     # line 2 of another satellite
        got = self.load(["SAT A", *a, "SAT B", b[0], corrupt, "SAT C", *mismatched])
        self.assertEqual(sorted(got), [10001])

    def test_bundled_files_load_completely(self):
        data = os.path.join(os.path.dirname(__file__), "..", "data", "tle")
        for name, expected in [("oneweb_gp.tle", 651), ("starlink_gp.tle", 10650)]:
            path = os.path.join(data, name)
            if os.path.exists(path):
                self.assertEqual(len(load_tle(path)), expected, name)


if __name__ == "__main__":
    unittest.main()
