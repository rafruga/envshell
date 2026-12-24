# SPDX-License-Identifier: AGPL-3.0-only
import unittest
from modules.envnotch.fullscreen import visible, fullscreen_on_monitor
from utils import settings_store

class NotchFullscreenTests(unittest.TestCase):
    def setUp(self):
        self.monitors = [
            {"id":0,"x":0,"y":0,"width":1920,"height":1080,"scale":1,"focused":True,"activeWorkspace":{"id":1}},
            {"id":1,"x":1920,"y":0,"width":1920,"height":1080,"scale":1,"activeWorkspace":{"id":2}},
        ]
    def client(self,flag=2,monitor=0,workspace=1,**kw):
        return {"fullscreen":flag, "monitor":monitor,"workspace":{"id":workspace},**kw}
    def test_modes(self):
        self.assertTrue(visible("always",True))
        self.assertFalse(visible("hide",True,True))
        self.assertFalse(visible("osd",True))
        self.assertTrue(visible("osd",True,True))
        self.assertTrue(visible("hide",False))
        self.assertTrue(visible("hide",True,False,True))
    def test_real_fullscreen_not_maximized(self):
        for flag,expected in [(0,False),(1,False),(2,True),(3,True)]:
            self.assertEqual(fullscreen_on_monitor(self.monitors,[self.client(flag)]),expected)
    def test_other_monitor_or_workspace(self):
        clients=[self.client(monitor=1,workspace=2),self.client(workspace=4),self.client(hidden=True),self.client(mapped=False)]
        self.assertFalse(fullscreen_on_monitor(self.monitors,clients,(0,0,1920,1080)))
        self.assertTrue(fullscreen_on_monitor(self.monitors,clients,(1920,0,1920,1080)))
    def test_special_and_preferences(self):
        self.monitors[0]["specialWorkspace"]={"id":-99}
        self.assertTrue(fullscreen_on_monitor(self.monitors,[self.client(workspace=-99)]))
        self.assertEqual(settings_store.validate("Notch.fullscreen-mode","osd"),"osd")
        with self.assertRaises(ValueError):settings_store.validate("Notch.fullscreen-mode","invalid")
