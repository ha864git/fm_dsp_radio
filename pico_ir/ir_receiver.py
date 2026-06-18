#
# NECフォーマットの赤外線リモコン信号を受信するクラス
#

from machine import Pin, Timer
import time

class ir_receiver(object):
    def __init__(self, port=28, buttons=[]):
        self.T = 562                        # NECフォーマットの基本単位（約562μs）
        self.Leader = [16*self.T, 8*self.T] # リーダーコードのパルス幅（約9ms + 4.5ms）
        self.Repeat = [16*self.T, 4*self.T] # リピートコードのパルス幅（約9ms + 2.25ms）
        self.Bit0 = [self.T, self.T]        # 0のパルス幅（約562μs + 562μs）
        self.Bit1 = [self.T, 3*self.T]      # 1のパルス幅（約562μs + 1687μs）

        leader_w = self.Leader[0] + self.Leader[1]
        repeat_w = self.Repeat[0] + self.Repeat[1]
        tolerance = (leader_w - repeat_w) / 2  # リーダーコードとリピートコードの幅の差を基準に許容誤差を設定

        self.Leader_width_min = leader_w - tolerance
        self.Leader_width_max = leader_w + tolerance

        self.Repeat_width_min = repeat_w - tolerance
        self.Repeat_width_max = repeat_w + tolerance

        bit0_w = self.Bit0[0] + self.Bit0[1]
        bit1_w = self.Bit1[0] + self.Bit1[1]
        tolerance = (bit1_w - bit0_w) / 2  # 0と1の幅の差を基準に許容誤差を設定

        self.Bit0_width_min = bit0_w - tolerance
        self.Bit0_width_max = bit0_w + tolerance

        self.Bit1_width_min = bit1_w - tolerance
        self.Bit1_width_max = bit1_w + tolerance

        self.BUFFER_SIZE = 128   # パルス幅を記録するバッファのサイズ
        self.pulses = [0] * self.BUFFER_SIZE  # バッファのサイズを設定
        self.write_pointer = 0   # 書き込みポインタ　割り込みハンドラで更新される
        self.read_pointer = 0    # 読み込みポインタ　check_ir()関数で更新される
        self.read_error = False  # 読み取りエラー状態フラグ
        self.read_bits = []      # 読み取ったビット列
        self.last_time = 0       # 前回の割り込み発生時刻 0は未初期化状態の目印として利用

        self.buttons = buttons    # 登録されたボタンコードのリスト（例: [[0x12345678, 6, 3], [0x12345678, 5, 2]])
        self.last_code = None  # 最後に読み取ったコードを記録（リピートコードの処理に利用）

        self.first_count = 0   # リピート間引きのカウンタ（最初の長押し判定用）
        self.repeat_count = 0  # リピート間引きのカウンタ（連続リピート判定用）
        self.repeat_times = 0  # リピート間引きのカウンタ（その後の連続リピート回数記憶）

        self.ir_pin = Pin(port, Pin.IN) # IR受信ピン
        self.ir_pin.irq(trigger=Pin.IRQ_FALLING, handler=self.__ir_irq) # 割り込み設定（立ち下がりで割り込み）
    
    def __ir_irq(self, pin):
        now = time.ticks_us()
        if self.last_time == 0:  # 初回の割り込み発生時は前回時刻が未初期化状態なので、単純に現在時刻を記録して終了
            self.last_time = now
            return
        
        width = time.ticks_diff(now, self.last_time)
        self.last_time = now
    
        next_write_pointer = self.write_pointer + 1 # 次の書き込み位置を計算
        if next_write_pointer >= self.BUFFER_SIZE:
            next_write_pointer = 0  # 書き込みポインタがバッファサイズを超える場合は先頭に戻す

        self.pulses[next_write_pointer] = width  # パルス幅を記録、write_pointerが示す位置は更新済み
        self.write_pointer = next_write_pointer

    def check_ir(self):
        ct = self.BUFFER_SIZE  # 読み取り回数の上限（無限ループ防止）
        while self.write_pointer != self.read_pointer and ct > 0:  # 新しいデータがあるか
            ct -= 1
            next_read_pointer = self.read_pointer + 1
            if next_read_pointer >= self.BUFFER_SIZE:
                next_read_pointer = 0  # 読み込みポインタがバッファサイズを超える場合は先頭に戻す
            self.read_pointer = next_read_pointer

            width = self.pulses[self.read_pointer]

            # リーダーパルス幅検出時の処理
            if width < self.Leader_width_max and width > self.Leader_width_min:
                self.read_error = False  # エラー状態をリセット
                self.read_bits = []      # ビット列をリセット
                self.last_code = None    # リピート用コード記憶をリセット
                continue  # 次のパルス幅の読み取りに進む

            # リピートパルス幅検出時の処理
            elif width < self.Repeat_width_max and width > self.Repeat_width_min:
                if self.last_code is not None:
                    if self.first_count > 0:  # 最初の長押し判定用カウンタが残っている場合
                        next_count = self.first_count - 1  # 最初の長押し判定用カウンタを減らす
                        self.first_count = next_count # 最初の長押し判定用カウンタを更新
                        if self.first_count == 0:  # 最初の長押し判定用カウンタが0になったらリピートコードを返す
                            self.repeat_count = self.repeat_times  # 連続リピート判定用回数をセット
                            return self.last_code
                    elif self.repeat_count > 0:  # 連続リピート判定 
                        next_count = self.repeat_count - 1  # 連続リピート判定用カウンタを減らす
                        self.repeat_count = next_count # 連続リピート判定用カウンタを更新
                        if self.repeat_count == 0:  # 連続リピート判定用カウンタが0になったらリピートコードを返す
                            self.repeat_count = self.repeat_times  # 連続リピート判定用回数をセット
                            return self.last_code
                continue
                
            elif not self.read_error:
                if width < self.Bit0_width_max and width > self.Bit0_width_min:
                    self.read_bits.append(0) # 0の幅なら
                elif width < self.Bit1_width_max and width > self.Bit1_width_min:
                    self.read_bits.append(1) # 1の幅なら
                else:
                    self.read_error = True   # エラーを設定　注意：リピートコードは108mSec後なので前エッジで必ずエラーになる
                    continue  # 次のパルス幅の読み取りに進む     

                # 3. 32ビットデータ受信完了時（通常押しの1回目）の処理
                if len(self.read_bits) == 32:  # 32ビットのコードが読み取れたら
                    value = 0
                    for i, b in enumerate(self.read_bits):
                        value |= (b << i)   # LSB-firstを32bitに変換

                    self.last_code = None  # リピート用のコード記憶をクリア
                    for button in self.buttons:
                        if button[0] == value:
                            self.last_code = value  # 登録されたコードならリピート処理のために記憶しておく
                            self.first_count = button[1]   # 最初の長押し判定用カウンタをセット
                            self.repeat_times = button[2]  # 連続リピート判定用回数をセット
                            break
                    return value

                elif len(self.read_bits) > 32:
                    self.read_error = True   # ビット数が多すぎる場合はエラー

        return None
            
def demo():
    import micropython
    micropython.alloc_emergency_exception_buf(100) # 割り込みハンドラ用の緊急例外バッファを確保

    # [コード, first_times(最初の長押し間引回数), repeat_times(その後の連続リピート間引回数)]
    repeat_buttons = [
                [ 0xe51abf40, 5, 2] ,   # Vol+
                [ 0xe11ebf40, 5, 2] ,   # Vol-
                [ 0xe41bbf40, 5, 5] ,   # CH+
                [ 0xe01fbf40, 5, 5] ,   # CH-
           ]

    receiver = ir_receiver(28, buttons=repeat_buttons) # IR受信クラスのインスタンスを作成 ポートは必要に応じて変更可能
    print("Ready to receive IR signals...")
    last_code_time = time.ticks_us()  # 最後にコードを受信した時刻の変数を現在時刻で初期化
    while True:
        code = receiver.check_ir()
        if code:
            custom_code = code & 0xFFFF
            data_code = (code >> 16) & 0xFF
            data_inv = (code >> 24) & 0xFF

            now = time.ticks_us()
            elapsed = time.ticks_diff(now, last_code_time)  # 最後にコードを受信してからの経過時間を計算（リピート時間評価用）
            last_code_time = now

            print(f"RAW: {hex(code)} | Custom: {hex(custom_code)} | Data: {hex(data_code)} (Inv: {hex(data_inv)}) {elapsed}us since last code")

if __name__ == "__main__":
    demo()