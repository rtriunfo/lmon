"""Temperatures, fans, RAPL power and batteries."""
import os
import unittest

from fakesys import FakeTestCase
from lmon import sensors


class CpuTempTest(FakeTestCase):
    def hwmon(self, n, name, temps):
        """temps: {label: millidegrees}; an empty label means no label file."""
        base = '/sys/class/hwmon/hwmon%d' % n
        self.root.write(base + '/name', name + '\n')
        for i, (label, val) in enumerate(temps.items(), 1):
            self.root.write('%s/temp%d_input' % (base, i), str(val))
            if label:
                self.root.write('%s/temp%d_label' % (base, i), label + '\n')

    def test_coretemp_package_beats_acpitz(self):
        self.hwmon(0, 'acpitz', {'': 27800})
        self.hwmon(4, 'coretemp', {'Core 0': 50000, 'Package id 0': 54000})
        path, src = sensors.find_cpu_temp(sensors.hwmon_dirs())
        self.assertEqual(src, 'coretemp Package id 0')
        self.assertEqual(self.root.p(path) and os.path.basename(path), 'temp2_input')

    def test_k10temp_prefers_tdie_over_offset_tctl(self):
        self.hwmon(1, 'k10temp', {'Tctl': 75000, 'Tdie': 48000})
        self.assertEqual(sensors.find_cpu_temp(sensors.hwmon_dirs())[1], 'k10temp Tdie')

    def test_arm_thermal_zone_then_acpitz(self):
        self.root.write('/sys/class/thermal/thermal_zone0/type', 'cpu-thermal\n')
        self.root.write('/sys/class/thermal/thermal_zone0/temp', '45000')
        self.hwmon(0, 'acpitz', {'': 27800})
        self.assertEqual(sensors.find_cpu_temp(sensors.hwmon_dirs())[1],
                         '/sys/class/thermal/thermal_zone0')
        self.root.remove('/sys/class/thermal')
        self.assertEqual(sensors.find_cpu_temp(sensors.hwmon_dirs())[1], 'acpitz')

    def test_hwmon_numeric_order(self):
        self.hwmon(10, 'b', {'': 1})
        self.hwmon(2, 'a', {'': 1})
        self.assertEqual([n for n, _ in sensors.hwmon_dirs()], ['a', 'b'])

    def test_nvme_shows_hottest_composite(self):
        self.hwmon(1, 'nvme', {'Composite': 41000, 'Sensor 1': 60000})
        self.hwmon(2, 'nvme', {'Composite': 47000})
        s = sensors.Sensors()
        v = {}
        s.sample(1.0, v)
        self.assertEqual(v['nvme'], 47.0)


class FanTest(FakeTestCase):
    def test_fans_skip_stopped_and_gpu_chips_and_use_max(self):
        self.root.write('/sys/class/hwmon/hwmon1/name', 'dell_smm\n')
        self.root.write('/sys/class/hwmon/hwmon1/fan1_input', '1183')
        self.root.write('/sys/class/hwmon/hwmon1/fan1_max', '6100')
        self.root.write('/sys/class/hwmon/hwmon1/fan2_input', '0')
        self.root.write('/sys/class/hwmon/hwmon3/name', 'amdgpu\n')
        self.root.write('/sys/class/hwmon/hwmon3/fan1_input', '3000')
        fans = sensors.find_fans(sensors.hwmon_dirs())
        self.assertEqual([(os.path.basename(p), mx, n) for p, mx, n in fans],
                         [('fan1_input', 6100, 'dell_smm')])


class RaplTest(FakeTestCase):
    def domain(self, n, name, uj=1000000, readable=True, mx=None):
        d = '/sys/class/powercap/' + n
        self.root.write(d + '/name', name + '\n')
        self.root.write(d + '/energy_uj', str(uj))
        if mx:
            self.root.write(d + '/max_energy_range_uj', str(mx))
        if not readable:
            os.chmod(self.root.p(d + '/energy_uj'), 0)
        return d

    def test_domains_by_name(self):
        self.domain('intel-rapl:0', 'package-0')
        self.domain('intel-rapl:0:0', 'core')
        self.domain('intel-rapl:0:1', 'uncore')
        self.domain('intel-rapl:0:2', 'dram')
        self.domain('intel-rapl:1', 'psys')
        self.domain('intel-rapl-mmio:0', 'package-0')    # a second interface, skipped
        self.root.mkdir('/sys/class/powercap/dtpm')
        self.assertEqual(sorted(sensors.rapl_domains()),
                         ['core', 'dram', 'package', 'psys', 'uncore'])

    @unittest.skipIf(os.getuid() == 0, 'root can read anything')
    def test_unreadable_counters_are_left_out(self):
        self.domain('intel-rapl:0', 'package-0', readable=False)
        self.domain('intel-rapl:0:0', 'core', readable=False)
        self.assertEqual(sensors.rapl_domains(), {})
        self.assertEqual(sensors.Power().meters, {})

    def test_cpu_is_core_and_pwr_is_package_plus_dram(self):
        p = sensors.Power({'package': ['p'], 'core': ['c'], 'uncore': ['u'], 'dram': ['d']})
        self.assertEqual(p.src, {'cpuw': 'RAPL core', 'uncore': 'RAPL uncore',
                                 'pwr': 'RAPL package+dram'})

    def test_psys_is_the_total_when_present(self):
        p = sensors.Power({'package': ['p'], 'core': ['c'], 'psys': ['s']})
        self.assertEqual(p.src['pwr'], 'RAPL psys')

    def test_package_only_gives_cpu_and_no_repeat(self):
        # AMD and some Intel parts: only the package counter.
        p = sensors.Power({'package': ['p']})
        self.assertEqual(p.src, {'cpuw': 'RAPL package'})

    def test_multi_socket_packages_are_summed(self):
        self.domain('intel-rapl:0', 'package-0', 1000000)
        self.domain('intel-rapl:1', 'package-1', 1000000)
        s = sensors.Power()
        v = {}
        s.sample(0.0, v)
        self.root.write('/sys/class/powercap/intel-rapl:0/energy_uj', '3000000')
        self.root.write('/sys/class/powercap/intel-rapl:1/energy_uj', '6000000')
        s.sample(2.0, v)
        self.assertAlmostEqual(v['cpuw'], 3.5)   # (2 J + 5 J) over 2 s

    def test_watts_and_wraparound(self):
        d = self.domain('intel-rapl:0', 'package-0', 999000000, mx=1000000000)
        s = sensors.Sensors()
        v = {}
        s.sample(0.0, v)
        self.assertEqual(v['cpuw'], 0.0)
        self.root.write(d + '/energy_uj', str(11000000))   # wrapped: +12 J
        s.sample(1.0, v)
        self.assertAlmostEqual(v['cpuw'], 12.0)

    def test_counter_lost_while_running(self):
        d = self.domain('intel-rapl:0', 'package-0')
        s = sensors.Power()
        v = {}
        s.sample(0.0, v)
        self.root.remove(d + '/energy_uj')
        s.sample(1.0, v)
        self.assertIsNone(v['cpuw'])


class BatteryTest(FakeTestCase):
    def bat(self, name, capacity, status, energy_full=50000000, typ='Battery', scope=None,
            power_now=None):
        p = '/sys/class/power_supply/' + name
        self.root.write(p + '/type', typ + '\n')
        self.root.write(p + '/capacity', str(capacity))
        self.root.write(p + '/status', status + '\n')
        self.root.write(p + '/energy_full', str(energy_full))
        if scope:
            self.root.write(p + '/scope', scope + '\n')
        if power_now is not None:
            self.root.write(p + '/power_now', str(power_now))

    def test_finds_system_batteries_only(self):
        self.bat('BAT0', 80, 'Full')
        self.bat('CMB0', 70, 'Full')
        self.bat('hidpp_battery_0', 50, 'Discharging', scope='Device')
        self.bat('AC', 0, 'Unknown', typ='Mains')
        self.assertEqual([os.path.basename(b) for b in sensors.find_batteries()], ['BAT0', 'CMB0'])

    def test_weighted_capacity_suffix_and_watts(self):
        self.bat('BAT0', 100, 'Full', energy_full=30000000)
        self.bat('BAT1', 50, 'Discharging', energy_full=10000000, power_now=8400000)
        st = sensors.battery_state(sensors.find_batteries())
        self.assertAlmostEqual(st['bat'], 87.5)
        self.assertEqual(st['bat_sfx'], '↓')
        self.assertAlmostEqual(st['bat_w'], 8.4)

    def test_suffixes(self):
        self.bat('BAT0', 60, 'Charging')
        self.assertEqual(sensors.battery_state(sensors.find_batteries())['bat_sfx'], '↑')
        self.bat('BAT0', 100, 'Full')
        self.assertEqual(sensors.battery_state(sensors.find_batteries())['bat_sfx'], '=')
        self.bat('BAT0', 100, 'Not charging')
        self.assertEqual(sensors.battery_state(sensors.find_batteries())['bat_sfx'], '')
