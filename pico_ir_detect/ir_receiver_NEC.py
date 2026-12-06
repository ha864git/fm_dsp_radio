#
# NECフォーマットの赤外線リモコン信号を受信するクラス
#

import array
from machine import Pin, Timer
import time

class ir_receiver(object):
    def __init__(self, port=28, buttons=[]):
        T = 562                   # 基本単位（約562μs）
        Repeat_interval = 108000  # リピート間隔（108mSec）

        Leader = [16 * T, 8 * T]
        Repeat = [16 * T, 4 * T]
        Bit0 = [1 * T, 1 * T]
        Bit1 = [1 * T, 3 * T]

        Leader_width = Leader[0] + Leader[1]
        Repeat_width = Repeat[0] + Repeat[1]
        bit0_width = Bit0[0] + Bit0[1]
        bit1_width = Bit1[0] + Bit1[1]

        tolerance = (Leader_width - Repeat_width) / 2  # 許容誤差を設定
        self.Leader_width_min = Leader_width - tolerance
        self.Leader_width_max = Leader_width + tolerance
        self.Repeat_width_min = Repeat_width - tolerance
        self.Repeat_width_max = Repeat_width + tolerance

        tolerance = (bit1_width - bit0_width) / 2  # 許容誤差を設定
        self.bit0_width_min = bit0_width - tolerance
        self.bit0_width_max = bit0_width + tolerance
        self.bit1_width_min = bit1_width - tolerance
        self.bit1_width_max = bit1_width + tolerance

        self.BUFFER_SIZE = 1024                                # バッファのサイズ
        self.times = array.array("I", [0] * self.BUFFER_SIZE)  # 時刻（4バイト整数）の配列
        self.write_pointer = 0   # 書き込みポインタ　割り込みハンドラで更新される
        self.read_pointer = 0    # 読み込みポインタ　check_ir()関数で更新される
        self.last_time = 0       # パルス幅測定用前回時刻（0は初期化用の値）

        self.read_bits = []      # 読み取ったビット列
        self.read_error = False  # 読み取りエラー状態フラグ
    
        self.buttons = buttons    # リピートボタン登録リスト（例: [[0x12345678, 6, 3], [0x12345678, 5, 2]])
        self.last_code = None     # リピート用コード記録

        self.first_count = 0      # リピート間引きのカウンタ（最初の長押し判定用）
        self.repeat_count = 0     # リピート間引きのカウンタ（連続リピート判定用）
        self.repeat_times = 0     # リピート間引きのカウンタ（その後の連続リピート回数記憶）

        self.ir_pin = Pin(port, Pin.IN)  # IR受信ピン
        self.ir_pin.irq(trigger=Pin.IRQ_FALLING, handler=self.__ir_irq) # 割り込み設定（立ち下がりで割り込み）
    
    def __ir_irq(self, pin):  # 割り込みハンドラー
        t = time.ticks_us()

        w = self.write_pointer + 1
        if w >= self.BUFFER_SIZE:
            w = 0

        self.times[w] = t   # 時刻

        self.write_pointer = w

    def check_ir(self):

        while self.write_pointer != self.read_pointer:
            # 新しいデータがある間繰り返す
            rp = self.read_pointer + 1
            if rp >= self.BUFFER_SIZE:
                rp = 0
            self.read_pointer = rp  # 読み取り位置を循環で更新

            if self.last_time == 0:
                # 最初の時刻データーは前回の時刻に設定して次へ
                self.last_time = self.times[rp]
                continue

            this_time = self.times[rp]
            width = time.ticks_diff(this_time, self.last_time)
            self.last_time = this_time

            if width < self.Leader_width_max and width > self.Leader_width_min:
                self.read_error = False  # エラー状態をリセット
                self.read_bits = []      # ビット列をリセット
                self.wait_data_complete = True  # Data待ち
                self.last_code = None    # リピート状態クリア
                self.__set_repeating(this_time) # リピート間隔継続判定

            elif width < self.Repeat_width_max and width > self.Repeat_width_min:
                if self.read_error:
                    continue
                self.__set_repeating(this_time) # リピート間隔継続判定
                if not self.last_code:
                    self.read_error = True
                    continue
                if self.__is_repeat(self.last_code):  # リピート間引き判定
                    return self.last_code  
                
            elif not self.read_error:
                if self.wait_data_complete:
                    if width < self.bit0_width_max and width > self.bit0_width_min:
                        self.read_bits.append(0)  # 0の幅なら
                    elif width < self.bit1_width_max and width > self.bit1_width_min:
                        self.read_bits.append(1)  # 1の幅なら
                    else:
                        self.read_error = True
                        continue
                    if len(self.read_bits) == 32:
                        self.wait_data_complete = False  # 受信完了待ちをクリア

                        value = 0
                        for i, b in enumerate(self.read_bits):
                            value |= (b << i)  # LSB-firstで変換
                        if self.__is_repeat(value):  # リピート間引き判定（初回は無条件True）
                            return value  
                    
                else:
                    self.read_error = True

        return None            
 
    
    # リピート継続判定
    #   Leaderを検出したタイミングで呼び出す
    #   this_time: Leaderを検出した時刻
    def __set_repeating(self, this_time):
        if self.last_code:
            if time.ticks_diff(this_time, self.last_Leader_time) > self.Repeat_interval_max:
                # リピート間隔より十分大きい時間になったらリピートをクリア
                self.last_code = None
        self.last_Leader_time = this_time
    
    # リピート判定
    #  　code: リピート判定するコード
    #　　codeがリピート対象かチェックして呼び出される度に間引く
    #    初回と間引き回数に達するとTrueを返す
    def __is_repeat(self, code):
        if self.last_code == None:
            # 最初に押されたとき
            self.last_code = code              # 押されたことを記憶
            self.repeat_code = None             # リピート非対象（デフォルト）を記憶
            for button in self.buttons:
                if button[0] == code:
                    self.repeat_code = code       # リピート対象となったコードを記憶
                    self.first_count = button[1]   # 最初の長押し判定用カウンタをセット
                    self.repeat_times = button[2]  # 連続リピート判定用回数をセット
                    break
            return True
                            
        elif self.repeat_code == code:
            # リピート対象で続いているとき
            if self.first_count > 0:                    # 最初の長押し判定用カウンタが残っている場合
                next_count = self.first_count - 1          # 最初の長押し判定用カウンタを減らす
                self.first_count = next_count              # 最初の長押し判定用カウンタを更新
                if next_count == 0:                        # 最初の長押し判定用カウンタが0になったらリピートコードを返す
                    self.repeat_count = self.repeat_times  # 連続リピート判定用回数をセット
                    return True
            elif self.repeat_count > 0:                 # 連続リピート判定 
                next_count = self.repeat_count - 1         # 連続リピート判定用カウンタを減らす
                self.repeat_count = next_count             # 連続リピート判定用カウンタを更新
                if next_count == 0:                        # 連続リピート判定用カウンタが0になったらリピートコードを返す
                    self.repeat_count = self.repeat_times  # 連続リピート判定用回数を再セット
                    return True

        return False


def demo():
    import micropython
    micropython.alloc_emergency_exception_buf(100)  # 割り込みハンドラ用の緊急例外バッファを確保

    # [コード, first_times(最初の長押し間引回数), repeat_times(その後の連続リピート間引回数)]
    repeat_buttons = [
                [ 0xe51abf40, 5, 2] ,   # Vol+
                [ 0xe11ebf40, 5, 2] ,   # Vol-
                [ 0xe41bbf40, 5, 5] ,   # CH+
                [ 0xe01fbf40, 5, 5] ,   # CH-
           ]

    receiver = ir_receiver(28, buttons=repeat_buttons)  # IR受信クラスのインスタンスを作成
    print("Ready to receive IR signals...")

    last_code_time = time.ticks_ms()  # 最後にコードを受信した時刻の変数を現在時刻で初期化
    while True:
        code = receiver.check_ir()
        if code:
            now = time.ticks_ms()
            # 最後にコードを受信してからの経過時間を計算（リピート時間評価用）
            elapsed = time.ticks_diff(now, last_code_time)
            last_code_time = now
            
            custom_code = code & 0xFFFF
            data_code = (code >> 16) & 0xFF
            data_inv = (code >> 24) & 0xFF

            print(f"RAW: {hex(code)} | Custom: {hex(custom_code)} | Data: {hex(data_code)} (Inv: {hex(data_inv)}) {elapsed}us since last code")

        time.sleep_ms(20)  # ダミー負荷（他の処理が入っても受信に影響しない評価）

if __name__ == "__main__":
    demo()
