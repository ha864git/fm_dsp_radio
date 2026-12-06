import time
import machine
import rp2
import array

sample_count = 0      # 計測カウンター
is_measuring = False  # 計測状態フラグ
last_pulse_time = 0   # 最後にパルスを受信した時刻（差分計算用）

BUFFER_SIZE = 1024                           # バッファのサイズ
times = array.array("I", [0] * BUFFER_SIZE)  # 時刻（4バイト整数）の配列
states = array.array("B", [0] * BUFFER_SIZE) # ピンの状態（1バイト整数 'B'）の配列

# 割り込みハンドラ
def ir_callback(pin):
    global sample_count, is_measuring
    t = time.ticks_us()           # 時刻
    s = 1 if pin.value() else 0   # Pin状態
    if not is_measuring:
        return
    if sample_count < BUFFER_SIZE:
        times[sample_count] = t   # 時刻
        states[sample_count] = s  # Pin状態
        w = sample_count + 1
        sample_count = w

# 赤外線入力ポート設定
ir_pin = machine.Pin(28, machine.Pin.IN, machine.Pin.PULL_UP)
# 割り込み設定
ir_pin.irq(trigger=machine.Pin.IRQ_RISING | machine.Pin.IRQ_FALLING, handler=ir_callback)

print("Waiting for IR signal...")
print("Press BOOTSEL button to start printing...")
is_measuring = True

while True:
    if is_measuring:
        if rp2.bootsel_button() == 1:  # BOOTSEL button チェック
            is_measuring = False  # 計測停止
            time.sleep(0.5)       # チャタリング防止
    if not is_measuring:
        for i in range(0, sample_count):
            if last_pulse_time == 0:
                last_pulse_time = times[i]
            else:
                width = time.ticks_diff(times[i], last_pulse_time)
                last_pulse_time = times[i]
                state = states[i]
                print(f"{i:03}: {state} {width}")
        break