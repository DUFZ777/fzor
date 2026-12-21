import unittest
from vpn_plan import check_overlap,rules
class Plan(unittest.TestCase):
    def test_existing(self):
        check_overlap([{'dst':'default'},{'dst':'192.0.2.0/30'},{'dst':'198.51.100.0/30'},{'dst':'203.0.113.1'},{'dst':'172.25.0.0/16'}],[], 'wg-sample-a test 192.0.2.1/32\nwg-sample-b test 203.0.113.1/32')
    def test_conflict(self):
        for network in ['10.0.0.0/8','10.77.70.2/32','10.77.70.0/24']:
            with self.assertRaises(ValueError):check_overlap([{'dst':network}],[],'')
    def test_allowed_ips_conflict(self):
        with self.assertRaises(ValueError):check_overlap([],[],'wg-sample-a test 0.0.0.0/0')
    def test_address_conflict(self):
        with self.assertRaises(ValueError):check_overlap([],[{'addr_info':[{'family':'inet','local':'10.77.70.1','prefixlen':32}]}],'')
    def test_rules(self):
        r=rules();self.assertIn('policy accept',r);self.assertNotIn('flush',r);self.assertIn('iifname "wg-fzor" counter drop',r);self.assertIn('oifname "wg-fzor" counter drop',r);self.assertIn('tcp dport 18793',r)
if __name__=='__main__':unittest.main(verbosity=2)
