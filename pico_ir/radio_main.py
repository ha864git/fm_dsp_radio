import ssd1306
import time
from machine import Pin, I2C
import framebuf
import radioRDA5807


class radioRDA5807c(radioRDA5807.RadioRDA5807):
    def __init__(self, i2c, stations=[]):
        super().__init__(i2c)
        if not self.address_found:  # RDA5807が見つからない場合は以降の初期化処理をスキップ
            return

        self.RDA5807M_REG_CONFIG = 0x02
        # Seek Up. 0 = Seek down; 1 = Seek up
        self.RDA5807M_REG_CONFIG_FLG_SEEKUP = 0x0200
        # Seek 0 = Disable stop seek; 1 = Enable
        self.RDA5807M_REG_CONFIG_FLG_SEEK = 0x0100
        self.RDA5807M_REG_STATUS = 0x0A
        # Seek/Tune Complete. 1 = Complete
        self.RDA5807M_REG_STATUS_FLG_STC = 0x4000

        self.end_frequency_MHz = 110.0
        self.volume = 3
        self.VOLUME_MAX = 15
        self.VOLUME_MIN = 0
        self.is_seeking_flag = False
        self.station_list = stations
        self.selected_station = 0
        self.frequency = self.start_frequency_MHz
        self.station_name = ""
        self.volume_offset = 0
        self.__set_station(self.selected_station)

    def __set_station(self, no):
        if len(self.station_list) > no:
            self.selected_station = no
            self.frequency = self.station_list[no][0]
            self.set_frequency_MHz(self.frequency)
            self.station_name = self.station_list[no][1]
            self.volume_offset = self.station_list[no][2]
            self.__volume_set()

    def select_station(self, no):
        if len(self.station_list) > no:
            if self.selected_station != no:
                self.__set_station(no)
                return True
        return False

    def select_station_up(self):
        if len(self.station_list) - 1 > self.selected_station:
            self.selected_station += 1
        else:
            self.selected_station = 0
        self.__set_station(self.selected_station)
        return True

    def select_station_down(self):
        if 0 < self.selected_station:
            self.selected_station -= 1
        else:
            self.selected_station = len(self.station_list) - 1
        self.__set_station(self.selected_station)
        return True

    def __volume_set(self):
        vm = self.volume + self.volume_offset
        if vm > self.VOLUME_MAX:
            vm = self.VOLUME_MAX
        elif vm < self.VOLUME_MIN:
            vm = self.VOLUME_MIN
        self.set_volume(vm)

    def volume_up(self):
        if self.volume < self.VOLUME_MAX:
            self.volume += 1
            self.__volume_set()
            return True
        return None

    def volume_down(self):
        if self.volume > self.VOLUME_MIN:
            self.volume -= 1
            self.__volume_set()
            return True
        return None

    def is_mute(self):
        return self.mute_flag

    def __frequency_set(self, freq):
        if self.start_frequency_MHz <= freq <= self.end_frequency_MHz:
            self.frequency = freq
            self.station_name = ""
            self.volume_offset = 0
            for i, station in enumerate(self.station_list):
                if station[0] == self.frequency:
                    self.__set_station(i)
                    return True
            self.__volume_set()
            self.set_frequency_MHz(self.frequency)
            return True
        return False

    def frequency_down(self):
        freq = round(self.frequency - 0.1, 1)
        if self.__frequency_set(freq):
            return True
        return False

    def frequency_up(self):
        freq = round(self.frequency + 0.1, 1)
        if self.__frequency_set(freq):
            return True
        return False

    def seek_up(self):
        self.is_seeking_flag = True
        self.update_reg(self.RDA5807M_REG_CONFIG,
                        (self.RDA5807M_REG_CONFIG_FLG_SEEKUP |
                         self.RDA5807M_REG_CONFIG_FLG_SEEK),
                        (self.RDA5807M_REG_CONFIG_FLG_SEEKUP | self.RDA5807M_REG_CONFIG_FLG_SEEK))

    def seek_down(self):
        self.is_seeking_flag = True
        self.update_reg(self.RDA5807M_REG_CONFIG,
                        (self.RDA5807M_REG_CONFIG_FLG_SEEKUP |
                         self.RDA5807M_REG_CONFIG_FLG_SEEK),
                        self.RDA5807M_REG_CONFIG_FLG_SEEK)

    def is_seeking(self):
        return self.is_seeking_flag

    def is_seeked(self):
        data = self.read_reg(self.RDA5807M_REG_STATUS)
        if data & self.RDA5807M_REG_STATUS_FLG_STC:
            self.is_seeking_flag = False
            freq = self.get_frequency_MHz()
            return self.__frequency_set(freq)
        return False


class ssd1306b(ssd1306.SSD1306_I2C):
    def __init__(self, width, height, i2c):
        super().__init__(width, height, i2c)

    # 文字を拡大してSSD1306のバッファに直接書き込む関数
    def draw_large_text(self, text, x, y, scale=2):
        char_w, char_h = 8, 8
        buf_w = char_w * len(text)
        buf_h = char_h
        buffer = bytearray((buf_w * buf_h) // 8)
        fb = framebuf.FrameBuffer(buffer, buf_w, buf_h, framebuf.MONO_HLSB)

        fb.text(text, 0, 0, 1)

        for px in range(buf_w):
            for py in range(buf_h):
                if fb.pixel(px, py):
                    self.fill_rect(x + (px * scale), y +
                                   (py * scale), scale, scale, 1)


stations = [
    # [周波数(MHz), 放送局名, 音量補正値]
    [76.4, "RADIO BERRY", 0],
    [79.5, "NACK5", 0],
    [78.0, "bayfm", 0],
    [80.0, "TOKYO FM", 0],
    [80.3, "NHK FM UTUNOMIYA", 2],
    [80.7, "NHK FM CHIBA", 2],
    [81.3, "J-WAVE", 0],
    [81.6, "NHK FM GUNMA", 2],
    [81.9, "NHK FM KANAGAWA", 2],
    [82.5, "NHK FM TOKYO", 2],
    [83.2, "NHK FM IBARAKI", 2],
    [84.7, "Fm yokohama", 0],
]

repeat_buttons = [
    # [リピート対象コード, 最初の長押間引き回数, 連続リピート間引き回数]
    [0xe51abf40, 5, 2],   # Vol+
    [0xe11ebf40, 5, 2],   # Vol-
    [0xe41bbf40, 5, 5],   # CH+
    [0xe01fbf40, 5, 5],   # CH-
    [0x857abf40, 5, 1],   # 放送切換-1を周波数upに代用
    [0x837cbf40, 5, 1],   # 放送切換-2を周波数upに代用
    [0x827dbf40, 5, 1],   # 放送切換-3を周波数upに代用
    [0xad52bc43, 5, 1],   # 字幕を周波数downに代用
]


def main():

    # 内蔵LEDを制御するPinオブジェクトを作成（電源ON/OFFの表示に利用）
    led = machine.Pin("LED", machine.Pin.OUT)

    # I2Cバスを初期化（I2C(0)はGPIO4をSDA、GPIO5をSCLに割り当て）
    i2c = I2C(0, sda=Pin(4), scl=Pin(5))

    oled = ssd1306b(128, 64, i2c)  # SSD1306 OLEDディスプレイを初期化（幅128ピクセル、高さ64ピクセル）

    oled.fill(0)  # ディスプレイをクリア（全てのピクセルを消灯）
    oled.show()   # ディスプレイに変更を反映（fill()でバッファをクリアした後、show()で実際の表示を更新）

    # RDA5807cクラスのインスタンスを作成し、I2Cバスと放送局リストを渡して初期化
    radio = radioRDA5807c(i2c, stations)

    # RDA5807 check
    if not radio.address_found:
        oled.fill(0)
        oled.text("Check the power", 0, 0)
        oled.text("switch.", 0, 16)
        oled.show()
        return

    radio.mono(True)                # force mono
    radio.bass_boost(True)          # enable bass boost
    is_powered = True

    import micropython
    micropython.alloc_emergency_exception_buf(100)  # 割り込みハンドラ用の緊急例外バッファを確保

    import ir_receiver
    # IR受信機を初期化（GPIO28を使用し、repeat_buttonsで指定されたボタンの繰り返し動作を設定）
    receiver = ir_receiver.ir_receiver(28, buttons=repeat_buttons)
    print("Ready to receive IR signals...")

    rssi = radio.get_signal_strength()
    last_rssi = rssi
    last_rssi_update = time.ticks_ms()
    update_disp = True

    while True:

        if radio.is_seeking():
            update_disp = False  # シーク中は表示を更新しない
            if radio.is_seeked():
                rssi = radio.get_signal_strength()
                last_rssi = rssi
                last_rssi_update = time.ticks_ms()
                update_disp = True

        if update_disp:
            oled.fill(0)
            if is_powered:
                vm = radio.volume
                if radio.is_mute():
                    oled.text('RSSI:' + str(rssi) + ' --MUTE--', 0, 0)
                else:
                    oled.text('RSSI:' + str(rssi) + ' Vol:' + str(vm), 0, 0)
                freq_str = "{:.1f}".format(radio.frequency)
                if len(freq_str) < 5:
                    freq_str = " " + freq_str
                oled.draw_large_text(freq_str, x=4, y=20, scale=3)
                oled.text(radio.station_name, 0, 48)
            oled.show()
            update_disp = False

        code = receiver.check_ir()  # IRコードの受信をチェックしてコードがあれば処理

        if radio.is_seeking():
            continue  # シーク中はIRコードの処理をスキップ

        if code:
            custom_code = code & 0xFFFF
            data_code = (code >> 16) & 0xFF
            data_inv = (code >> 24) & 0xFF
            print(
                f"RAW: {hex(code)} | Custom: {hex(custom_code)} | Data: {hex(data_code)} (Inv: {hex(data_inv)})")

            if is_powered:
                if custom_code == 0xBF40:
                    if data_code == 0x1A:  # Vol+ コード
                        if radio.is_mute():
                            radio.mute(False)  # 音量操作があったらミュート解除
                            update_disp = True
                        elif radio.volume_up():  # 音量が変わったら表示更新
                            update_disp = True

                    elif data_code == 0x1E:  # Vol- コード
                        if radio.is_mute():
                            radio.mute(False)  # 音量操作があったらミュート解除
                            update_disp = True
                        elif radio.volume_down():  # 音量が変わったら表示更新
                            update_disp = True

                    elif data_code == 0x1b:  # CH+ コード
                        radio.select_station_up()
                        update_disp = True

                    elif data_code == 0x1f:  # CH- コード
                        radio.select_station_down()
                        update_disp = True

                    elif data_code >= 1 and data_code <= 12:  # 数字ボタンのコード
                        if radio.select_station(data_code - 1):  # チャンネルが変わったら表示更新
                            update_disp = True

                    elif data_code == 0x0f:  # 入力切替をミュートに代用
                        radio.mute(not radio.is_mute())  # ミュートのON/OFFを切り替え
                        update_disp = True

                    elif data_code == 0x12:  # 電源
                        radio.mute(True)
                        led.on()
                        is_powered = False
                        update_disp = True

                    elif data_code == 0x13:  # 音声切り替えボタンをseekに代用
                        oled.fill(0)
                        oled.text("-- seek up --", 0, 0)
                        oled.show()
                        radio.seek_up()

                    elif data_code == 0x7a or data_code == 0x7c or data_code == 0x7d:  # 放送切換を周波数upに代用
                        if radio.frequency_up():
                            update_disp = True

                elif custom_code == 0xbc43 and data_code == 0x52:  # 字幕ボタンを周波数downに代用
                    if radio.frequency_down():
                        update_disp = True

            else:
                if custom_code == 0xBF40 and data_code == 0x12:  # 電源
                    radio.mute(False)
                    led.off()
                    is_powered = True
                    update_disp = True

        # rssi 表示更新管理
        now = time.ticks_ms()
        if time.ticks_diff(now, last_rssi_update) > 500:
            rssi = radio.get_signal_strength()
            last_rssi_update = now
            if rssi != last_rssi:
                last_rssi = rssi
                update_disp = True


if __name__ == "__main__":
    main()
