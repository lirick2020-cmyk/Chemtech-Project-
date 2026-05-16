"""
Team Name: Chemtech
Authors: Jun Cheng Li, Owen Xue and Kelvin He
Last modification date: May 5

Description:
This code controls an automated titration system using a Raspberry Pi Pico W.
The system measures pH values using a PH-4502C pH sensor module and an
ADS1115 analog-to-digital converter, then automatically controls a servo
motor to dispense titrant until the target pH is reached.

Code Citation:
Parts of the pH sensor reading and voltage conversion logic were developed
with the help of the following blog post:

Andrew Grabbs. "Cheap pH Meter for Raspberry Pi with ADS1115 and PH4502C"
https://www.andrewgrabbs.com/interests/hydroponics/cheap-ph-meter-for-raspberry-pi-with-ads1115-and-ph4502c/
Furthermore, the lcd logic were developped with the help of the artificial intelligence ChatGPT.
"""

from machine import Pin, PWM, I2C
from pico_gpio_lcd import GpioLcd
from ads1x15 import ADS1115
import time


# ---------------- CUSTOM RESTART ----------------
class EmergencyRestart(Exception):
    """Custom exception used to restart the system after emergency stop."""
    pass



# ---------------- LCD ----------------

# AI TOOL USAGE DECLARATION
# Date: May 1
#
# Portions of the LCD interface and LCD display handling
# logic were generated with the assistance of ChatGPT.
#
# Prompt used:
# "Generate me a Python code for a Raspberry Pi Pico W
# using a 16x2 LCD. Include functions for displaying text, clearing the display,
#moving the cursor, showing loading/progress messages during an
#automated titration process.


lcd = GpioLcd(
    rs_pin=Pin(0),
    enable_pin=Pin(1),
    d4_pin=Pin(2),
    d5_pin=Pin(3),
    d6_pin=Pin(4),
    d7_pin=Pin(5),
    num_lines=2,
    num_columns=16
)

# ---------------- BUTTONS ----------------
button = Pin(14, Pin.IN, Pin.PULL_UP)
emergency_button = Pin(13, Pin.IN, Pin.PULL_UP)

# ---------------- SERVO ----------------
servo = PWM(Pin(15))
servo.freq(50)



# ---------------- ADS1115 ----------------
i2c = I2C(0, scl=Pin(17), sda=Pin(16))
adc = ADS1115(i2c)

# ---------------- SETTINGS ----------------
TARGET_PH = 8.2
FAST_ZONE = TARGET_PH - 2.0
MID_ZONE = TARGET_PH - 0.5

FAST_ANGLE = 70
MIN_DRIP_ANGLE = 8

SLOPE_SLOWDOWN = 0.20
ENDPOINT_STABLE_DELTA = 0.03

titration_active = False
initial_ph = None
previous_ph = None


# ---------------- SERVO ----------------
def set_servo_angle(angle):
    """
    Sets the servo motor to a specified angle by converting
    the angle into a PWM duty cycle signal.
    """

    min_duty = 1638
    max_duty = 8192
    duty = int(min_duty + (angle / 180.0) * (max_duty - min_duty))
    servo.duty_u16(duty)


def stop_servo():
    """
    Stops the servo motor by disabling the PWM signal.
    """

    servo.duty_u16(0)


# ---------------- EMERGENCY ----------------
def emergency_stop():
    """
    Immediately stops the titration system, disables the
    servo motor, displays an emergency message on the LCD,
    and waits for a restart command.
    """

    global titration_active

    titration_active = False
    stop_servo()
    set_servo_angle(0)

    while emergency_button.value() == 0:
        time.sleep(0.05)

    lcd.clear()
    lcd.putstr("EMERGENCY STOP")
    lcd.move_to(0, 1)
    lcd.putstr("Hold=Restart")

    hold_to_continue()

    raise EmergencyRestart()


# ---------------- HOLD FUNCTION ----------------
def hold_to_continue(prompt1="Hold to continue", prompt2=""):
    """
    Waits for the user to hold the main button long enough
    to confirm an action while displaying prompts on the LCD.
    """

    total_blocks = 16
    hold_time = 0.4
    block_time = hold_time / total_blocks

    while button.value() == 0:
        time.sleep(0.05)

    lcd.clear()
    lcd.putstr(prompt1)

    if prompt2:
        lcd.move_to(0, 1)
        lcd.putstr(prompt2)

    while True:

        if emergency_button.value() == 0:
            emergency_stop()

        if button.value() == 0:

            lcd.clear()
            lcd.putstr("Loading...")

            for i in range(total_blocks):

                if emergency_button.value() == 0:
                    emergency_stop()

                if button.value() == 1:
                    lcd.clear()
                    lcd.putstr(prompt1)

                    if prompt2:
                        lcd.move_to(0, 1)
                        lcd.putstr(prompt2)

                    break

                lcd.move_to(i, 1)
                lcd.putstr(chr(255))
                time.sleep(block_time)

            else:
                while button.value() == 0:
                    time.sleep(0.05)

                return True


# ---------------- HOLD FROM PRESSED ----------------
def hold_from_pressed():
    """
    Detects whether the main button has been held long enough
    to trigger a pause or confirmation action.
    """

    total_blocks = 16
    hold_time = 0.4
    block_time = hold_time / total_blocks

    lcd.clear()
    lcd.putstr("Loading...")

    for i in range(total_blocks):

        if emergency_button.value() == 0:
            emergency_stop()

        if button.value() == 1:
            return False

        lcd.move_to(i, 1)
        lcd.putstr(chr(255))
        time.sleep(block_time)

    while button.value() == 0:
        time.sleep(0.05)

    return True


# ---------------- PAUSE ----------------
def pause_system():
    """
    Temporarily pauses the titration process and stops the
    servo motor until the user resumes operation.
    """

    global titration_active

    titration_active = False
    stop_servo()
    set_servo_angle(0)

    hold_to_continue("Paused", "Hold=Resume")

    titration_active = True


# ---------------- PH ----------------
# The pH sensor reading method, ADS1115 integration,
# and voltage-to-pH conversion logic were developed
# with reference to the following source:
#
# Andrew Grabbs
# "Cheap pH Meter for Raspberry Pi with ADS1115 and PH4502C"
# https://www.andrewgrabbs.com/interests/hydroponics/cheap-ph-meter-for-raspberry-pi-with-ads1115-and-ph4502c/
# ---------------------------------------------------------
def read_ph():
    """
    Reads analog pH data from the ADS1115 module, averages
    multiple readings for stability, and converts the value
    into a calibrated pH measurement.
    """

    global titration_active

    total = 0

    for _ in range(4):

        if emergency_button.value() == 0:
            emergency_stop()

        if titration_active and button.value() == 0:
            if hold_from_pressed():
                pause_system()

        total += adc.read(0)
        time.sleep(0.05)

    raw = total / 4

    ph = (-0.000579 * raw) + 16.43

    return round(ph, 2)


# ---------------- COUNTDOWN ----------------
def countdown():
    """
    Displays a countdown on the LCD before the titration
    process begins.
    """

    for i in range(5, 0, -1):

        if emergency_button.value() == 0:
            emergency_stop()

        lcd.clear()
        lcd.putstr("Starting in")
        lcd.move_to(0, 1)
        lcd.putstr(str(i))
        time.sleep(1)


# ---------------- CALIBRATION ----------------
def calibration_mode():
    """
    Displays live pH readings to allow the user to verify
    and calibrate the sensor before starting titration.
    """

    hold_to_continue("Calibrate pH?", "Hold=Start")

    while True:

        if emergency_button.value() == 0:
            emergency_stop()

        if button.value() == 0:
            if hold_from_pressed():
                return

        ph = read_ph()

        lcd.clear()
        lcd.putstr("pH: " + str(ph))
        lcd.move_to(0, 1)
        lcd.putstr("Hold=StartTit")

        time.sleep(0.1)


# ---------------- TITRATION ----------------
def titration():
    """
    Main titration control loop that continuously measures
    pH and adjusts the servo motor flow rate until the
    target pH endpoint is reached.
    """

    global titration_active
    global initial_ph
    global previous_ph

    titration_active = True

    initial_ph = read_ph()
    previous_ph = initial_ph

    if abs(TARGET_PH - initial_ph) < 0.2:
        initial_ph = TARGET_PH - 0.2

    while True:

        if emergency_button.value() == 0:
            emergency_stop()

        ph = read_ph()
        delta_ph = ph - previous_ph

        # -------- SMART ENDPOINT --------
        if ph >= TARGET_PH and abs(delta_ph) <= ENDPOINT_STABLE_DELTA:
            titration_active = False
            set_servo_angle(0)

            hold_to_continue("Titration Done", "Hold=Restart")
            return

        # -------- ZONE A: FAR --------
        if ph < FAST_ZONE:
            angle = FAST_ANGLE

        # -------- ZONE B: MID --------
        elif FAST_ZONE <= ph < MID_ZONE:

            angle = int(
                FAST_ANGLE *
                (TARGET_PH - ph) /
                (TARGET_PH - FAST_ZONE)
            )

            angle = max(20, angle)

        # -------- ZONE C: NEAR --------
        else:
            angle = MIN_DRIP_ANGLE

        # -------- SLOPE CONTROL --------
        if delta_ph >= SLOPE_SLOWDOWN:
            angle = max(MIN_DRIP_ANGLE, angle // 2)

        angle = max(0, min(90, angle))

        set_servo_angle(angle)

        # -------- SCREEN A --------
        lcd.clear()
        lcd.putstr("pH:" + str(ph))
        lcd.move_to(0, 1)
        lcd.putstr("Hold=Pause")
        time.sleep(0.3)

        # -------- SCREEN B --------
        lcd.clear()
        lcd.putstr("dPH:" + str(round(delta_ph, 2)))
        lcd.move_to(0, 1)
        lcd.putstr("Flow:" + str(angle))
        time.sleep(0.3)

        previous_ph = ph


# ---------------- MAIN LOOP ----------------
while True:
    try:

        lcd.clear()
        lcd.putstr("Welcome")
        time.sleep(2)

        lcd.clear()
        lcd.putstr("Red=Emergency")
        lcd.move_to(0, 1)
        lcd.putstr("Black=Activate")
        time.sleep(5)

        calibration_mode()
        countdown()
        titration()

    except EmergencyRestart:
        continue
