import pathlib, sys
sys.path.insert(0, str(pathlib.ath(__file__).resolve().parents[1]))
from services.product_utils import normalize_code, parse_quantity, format_quantity
print(normalize_code(' bn22-1 '))
print(normalize_code('8572'))
print(parse_quantity('69,75'))
print(parse_quantity(' 10.5 '))
print(format_quantity(69.75))
print(format_quantity(150.0))
