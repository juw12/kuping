"""Earshot - where the A-weighting numbers in EarshotCore.h come from.

    python3 firmware/host_test/design_filter.py

A-weighting (IEC 61672-1) is four high-pass corners (20.6 Hz twice, 107.7 Hz, 737.9 Hz) and
two low-pass corners at 12,194 Hz. Each becomes one first-order digital filter at 48 kHz by
the bilinear transform. The two low-pass filters are designed at the corner that keeps the
whole filter closest to the standard from 20 Hz to 10 kHz, because at 48 kHz a low-pass at
the true 12,194 Hz bends the curve by 0.7 dB at 8 kHz. Prints the Q30 numbers and the curve.
"""
import cmath
import math

SAMPLE_RATE = 48000.0
HIGH_PASS = [20.598997, 20.598997, 107.65265, 737.86223]
Q = 30
THIRDS = [20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000,
          1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000]


def standard(frequency):
    """The standard's formula, in dB relative to 1 kHz."""
    def raw(f):
        f2 = f * f
        return (12194.217 ** 2 * f2 * f2) / (
            (f2 + 20.598997 ** 2) * math.sqrt((f2 + 107.65265 ** 2) * (f2 + 737.86223 ** 2)) * (f2 + 12194.217 ** 2)
        )
    return 20 * math.log10(raw(frequency) / raw(1000.0))


def sections(low_pass_corner):
    """(kind, pole, gain) of the six filters, rounded to Q30 as the firmware holds them."""
    built = []
    for corner in HIGH_PASS:
        k = math.tan(math.pi * corner / SAMPLE_RATE)
        built.append(("high", (1 - k) / (1 + k), 1 / (1 + k)))
    for _ in range(2):
        k = math.tan(math.pi * low_pass_corner / SAMPLE_RATE)
        built.append(("low", (1 - k) / (1 + k), k / (1 + k)))
    return [(kind, round(pole * 2 ** Q), round(gain * 2 ** Q)) for kind, pole, gain in built]


def gain(built, frequency):
    z = cmath.exp(-2j * math.pi * frequency / SAMPLE_RATE)
    total = 1.0 + 0j
    for kind, pole, section_gain in built:
        numerator = (1 - z) if kind == "high" else (1 + z)
        total *= (section_gain / 2 ** Q) * numerator / (1 - (pole / 2 ** Q) * z)
    return abs(total)


def difference(built, frequency):
    return 20 * math.log10(gain(built, frequency) / gain(built, 1000.0)) - standard(frequency)


def worst(built):
    return max(abs(difference(built, frequency)) for frequency in THIRDS if frequency <= 10000)


def main():
    corner = min((9000 + 10 * step for step in range(330)), key=lambda value: worst(sections(value)))
    built = sections(corner)
    print(f"low-pass design corner: {corner} Hz; worst difference 20 Hz to 10 kHz: {worst(built):.3f} dB")
    print("const Section A_SECTIONS[6] = {")
    for kind, pole, section_gain in built:
        print(f"    {{{'true' if kind == 'high' else 'false'}, {pole}, {section_gain}}},")
    print("};")
    print(f"const int32_t A_OUTPUT_SCALE_Q16 = {round(2 ** 16 / gain(built, 1000.0))};")
    print("\n     Hz   standard   filter   difference (dB)")
    for frequency in THIRDS:
        wanted = standard(frequency)
        print(f"{frequency:>7}  {wanted:>8.2f}  {wanted + difference(built, frequency):>7.2f}  {difference(built, frequency):>+6.2f}")


if __name__ == "__main__":
    main()
