#
# SONYフォーマットの赤外線リモコン信号を受信するクラス
#

import array
from machine import Pin, Timer
import time

class ir_receiver(object):
    def __init__(self, port=28, buttons=[]):
        T = 600                  # 基本単位（600μs）
        Repeat_interval = 45000  # リピート間隔（45mSec）
        Tailer_width = 3000      # Tailer時間（3ms）AEHAと処理構造を同じにする為に設定

        Leader = [0 * T, 4 * T]
        Bit0 = [1 * T, 1 * T]
        Bit1 = [1 * T, 2 * T]

        tolerance = (Leader[1] - Bit1[1]) / 2  # 許容誤差を設定
        self.Leader_width_min = Leader[1] - tolerance
        self.Leader_width_max = Leader[1] + tolerance
    
        tolerance = (Bit1[1] - Bit0[1]) / 2  # 許容誤差を設定
        self.bit_L_width_min = Bit0[0] - tolerance
        self.bit_L_width_max = Bit0[0] + tolerance
        self.bit0_H_width_min = Bit0[1] - tolerance
        self.bit0_H_width_max = Bit0[1] + tolerance
        self.bit1_H_width_min = Bit1[1] - tolerance
        self.bit1_H_width_max = Bit1[1] + tolerance

        self.Repeat_interval_max = Repeat_interval * 1.5  # 50% margin
        self.Tailer_max = Tailer_width * 1.5  # 50% margin

        self.BUFFER_SIZE = 1024                                # バッファのサイズ
        self.times = array.array("I", [0] * self.BUFFER_SIZE)  # 時刻（4バイト整数）の配列
        self.states = array.array("B", [0] * self.BUFFER_SIZE) # ピンの状態（1バイト整数 'B'）の配列

        self.write_pointer = 0   # 書き込みポインタ　割り込みハンドラで更新される
        self.read_pointer = 0    # 読み込みポインタ　check_ir()関数で更新される
        self.last_time = 0       # パルス幅測定用前回時刻（0は初期化用の値）

        self.read_bits = []      # 読み取ったビット列
        self.read_error = False  # 読み取りエラー状態フラグ
        self.wait_data_complete = False  # Data待ち
        self.wait_bit_complete = False  # bit読み取り完了待ち

        self.buttons = buttons    # リピートボタン登録リスト（例: [[0x12345678, 6, 3], [0x12345678, 5, 2]])
        self.last_code = None     # リピート用コード記録
        self.last_Leader_time = 0 # リピート終了判定用、前回のLeader判定時刻
        self.repeat_code = None   # リピート対象となったlast_codeを記憶
        self.first_count = 0      # リピート間引きのカウンタ（最初の長押し判定用）
        self.repeat_count = 0     # リピート間引きのカウンタ（連続リピート判定用）
        self.repeat_times = 0     # リピート間引きのカウンタ（その後の連続リピート回数記憶）

        self.ir_pin = Pin(port, Pin.IN)  # IR受信ピン
        self.ir_pin.irq(trigger=Pin.IRQ_RISING | Pin.IRQ_FALLING, handler=self.__ir_irq)  # 割り込み設定（両エッジ割り込み）

    def __ir_irq(self, pin):  # 割り込みハンドラー
        t = time.ticks_us()
        s = 1 if pin.value() else 0

        w = self.write_pointer + 1
        if w >= self.BUFFER_SIZE:
            w = 0

        self.times[w] = t   # 時刻
        self.states[w] = s  # Pin状態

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
            state = self.states[rp]
            self.last_time = this_time

            if state == 1:   # 立ち上がりエッジ（発光終了時）

                if width < self.Leader_width_max and width > self.Leader_width_min:
                    # Leaderを検出
                    self.read_error = False  # エラー状態をリセット
                    self.read_bits = []      # ビット列をリセット
                    self.wait_data_complete = True  # Data/Address待ち
                    self.wait_bit_complete = False  # bitの前半待ち
                    self.__set_repeating(this_time) # リピート間隔（45mSec）継続判定

                elif not self.read_error:
                    if self.wait_data_complete and self.wait_bit_complete:
                        # Bit完了待ち状態（パルス幅による0/1判定）
                        if width < self.bit0_H_width_max and width > self.bit0_H_width_min:
                            self.read_bits.append(0)  # 0の幅なら
                            self.wait_bit_complete = False  # 次の状態へ遷移
                        elif width < self.bit1_H_width_max and width > self.bit1_H_width_min:
                            self.read_bits.append(1)  # 1の幅なら
                            self.wait_bit_complete = False  # 次の状態へ遷移
                        else:
                            self.read_error = True
                    else:
                        self.read_error = True

            else:   # 立ち下がりエッジ（発光開始時）

                if not self.read_error:
                    if self.wait_data_complete and not self.wait_bit_complete:
                        # Bit開始待ち状態
                        if width < self.bit_L_width_max and width > self.bit_L_width_min:
                            self.wait_bit_complete = True  # 次の状態へ遷移
                        else:
                            self.read_error = True
                    else:
                        self.read_error = True

        if self.read_error:  # 受信エラー状態ならTailerチェックしない
            return None
        elif not self.wait_data_complete:  # 受信完了待ちでないならTailerチェックしない
            return None
        elif self.wait_bit_complete:  # Bitデータが完了していないなら完了チェックしない
            return None

        elif time.ticks_diff(time.ticks_us(), self.last_time) > self.Tailer_max:
            self.wait_data_complete = False  # 受信完了待ちをクリア

            if len(self.read_bits) in (12, 15, 20):  # 規定のビット長なら変換、以外はエラー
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
                [ 0x92, 13, 5] ,   # Vol+
                [ 0x93, 13, 5] ,   # Vol-
                [ 0x90, 13, 11] ,   # CH+
                [ 0x91, 13, 11] ,   # CH-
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

            data = code & 0x7F
            address = (code >> 7) & 0x1FF

            print(f"RAW: {hex(code)} | Data: {hex(data)} | Address: {hex(address)} | {elapsed}ms since last code")

        time.sleep_ms(20)  # ダミー負荷（他の処理が入っても受信に影響しない評価）

if __name__ == "__main__":
    demo()
