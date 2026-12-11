from cocganimetbotu.device.ldplayer import parse_list2


def test_parse_list2_stopped_instance():
    (inst,) = parse_list2("0,LDPlayer,0,0,0,-1,-1,1280,720,240\r\n")
    assert inst.index == 0 and inst.title == "LDPlayer"
    assert not inst.android_started and inst.pid == -1
    assert (inst.width, inst.height, inst.dpi) == (1280, 720, 240)
    assert inst.adb_serial == "emulator-5554"


def test_parse_list2_running_and_comma_in_title():
    text = "0,LDPlayer,264528,198114,1,10240,11000,1280,720,240\n1,Farm, ikinci,0,0,0,-1,-1,1600,900,240\n"
    a, b = parse_list2(text)
    assert a.android_started and a.vbox_pid == 11000 and a.bind_hwnd == 198114
    assert b.title == "Farm, ikinci" and b.adb_serial == "emulator-5556"


def test_parse_list2_ignores_garbage():
    assert parse_list2("\nhata\n1,2,3\n") == []
