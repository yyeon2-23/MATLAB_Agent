"""설정과 표시에서 modifier 및 문자 키를 함께 관리한다."""
def hotkey_spec(config):
    return config.get('hotkey_modifiers',3),config.get('hotkey_key',0x4D)


def hotkey_label(config):
    modifiers,key=hotkey_spec(config)
    parts=[name for flag,name in ((2,'Ctrl'),(1,'Alt'),(4,'Shift'),(8,'Win')) if modifiers & flag]
    return '+'.join(parts+[chr(key)])
