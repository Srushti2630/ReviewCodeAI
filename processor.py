from math_utils import divide_numbers

def process_data(value):
    # This will crash if value is 0
    # The AI should use the graph to see how divide_numbers works
    result = divide_numbers(100, value)
    return f"Result is: {result}"

if __name__ == "__main__":
    # Potential Bug: value 0 is passed
    print(process_data(0))
