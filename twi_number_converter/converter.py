# # converter.py
# import re
# from typing import Union, List, Tuple
# import json
# import pickle

# class TwiNumberConverter:
#     """
#     A model to identify and convert Twi numbers to digits.
#     Supports numbers from 0 to millions.
#     """

#     def __init__(self):
#         # Basic numbers (0-10)
#         self.basic_numbers = {
#             'hwee': 0,
#             'hwɛ': 0,
#             'baako': 1,
#             'mmienu': 2,
#             'mmiɛnsa': 3,
#             'mmiensa': 3,
#             'ɛnan': 4,
#             'enum': 4,
#             'anum': 5,
#             'nsia': 6,
#             'nson': 7,
#             'nwɔtwe': 8,
#             'nwotwe': 8,
#             'nkron': 9,
#             'du': 10,
#             'ɔbaako': 1,
#             'mmaanu': 2,
#         }

#         # Tens (10-90)
#         self.tens = {
#             'du': 10,
#             'aduonu': 20,
#             'aduasa': 30,
#             'ɛduanan': 40,
#             'aduonum': 50,
#             'aduɔsia': 60,
#             'aduosia': 60,
#             'aduɔson': 70,
#             'aduoson': 70,
#             'aduɔwɔtwe': 80,
#             'aduowotwe': 80,
#             'aduɔnkron': 90,
#             'aduonkron': 90,
#         }

#         # Multipliers
#         self.multipliers = {
#             'ɔha': 100,
#             'oha': 100,
#             'apem': 1000,
#             'ɔpepem': 10000,
#             'opepem': 10000,
#             'ɔpedu': 100000,
#             'opedu': 100000,
#             'ɔpepenu': 1000000,
#             'opepenu': 1000000,
#         }

#         # Conjunctions
#         self.conjunctions = ['ne', 'na']

#     def normalize_text(self, text: str) -> str:
#         """Normalize input text for processing"""
#         text = text.lower().strip()
#         text = re.sub(r'\s+', ' ', text)
#         return text

#     def is_twi_number(self, text: str) -> bool:
#         """Check if text contains Twi numbers"""
#         text = self.normalize_text(text)
#         words = text.split()

#         all_dicts = {**self.basic_numbers, **self.tens, **self.multipliers}

#         for word in words:
#             if word in all_dicts or word in self.conjunctions:
#                 return True
#         return False

#     def parse_compound_number(self, text: str) -> int:
#         """Parse compound Twi numbers"""
#         text = self.normalize_text(text)
#         words = text.split()

#         total = 0
#         current = 0

#         i = 0
#         while i < len(words):
#             word = words[i]

#             if word in self.conjunctions:
#                 i += 1
#                 continue

#             if word in self.basic_numbers:
#                 current += self.basic_numbers[word]

#             elif word in self.tens:
#                 current += self.tens[word]

#             elif word in self.multipliers:
#                 multiplier = self.multipliers[word]

#                 if current == 0:
#                     current = 1

#                 current *= multiplier
#                 total += current
#                 current = 0

#             i += 1

#         total += current
#         return total

#     def convert_to_digit(self, text: str) -> Union[int, None]:
#         """Convert Twi number text to digit"""
#         if not self.is_twi_number(text):
#             return None

#         try:
#             return self.parse_compound_number(text)
#         except Exception as e:
#             print(f"Error converting '{text}': {e}")
#             return None

#     def extract_numbers(self, text: str) -> List[Tuple[str, int]]:
#         """Extract all Twi numbers from text and convert them"""
#         text = self.normalize_text(text)
#         results = []

#         all_number_words = list(self.basic_numbers.keys()) + \
#                           list(self.tens.keys()) + \
#                           list(self.multipliers.keys()) + \
#                           self.conjunctions

#         pattern = r'\b(' + '|'.join(all_number_words) + r')(?:\s+(' + \
#                   '|'.join(all_number_words) + r'))*\b'

#         matches = re.finditer(pattern, text)

#         for match in matches:
#             number_text = match.group(0)
#             digit = self.convert_to_digit(number_text)
#             if digit is not None:
#                 results.append((number_text, digit))

#         return results

#     def save_model(self, filepath: str, format: str = 'pickle'):
#         """
#         Save the model to disk

#         Args:
#             filepath: Path where to save the model
#             format: 'pickle' or 'json'
#         """
#         if format == 'pickle':
#             with open(filepath, 'wb') as f:
#                 pickle.dump(self, f)
#             print(f"✓ Model saved to {filepath} (pickle format)")

#         elif format == 'json':
#             model_data = {
#                 'basic_numbers': self.basic_numbers,
#                 'tens': self.tens,
#                 'multipliers': self.multipliers,
#                 'conjunctions': self.conjunctions
#             }
#             with open(filepath, 'w', encoding='utf-8') as f:
#                 json.dump(model_data, f, ensure_ascii=False, indent=2)
#             print(f"✓ Model saved to {filepath} (JSON format)")

#         else:
#             raise ValueError("Format must be 'pickle' or 'json'")

#     @staticmethod
#     def load_model(filepath: str, format: str = 'pickle'):
#         """
#         Load the model from disk

#         Args:
#             filepath: Path to the saved model
#             format: 'pickle' or 'json'

#         Returns:
#             TwiNumberConverter instance
#         """
#         if format == 'pickle':
#             with open(filepath, 'rb') as f:
#                 model = pickle.load(f)
#             print(f"✓ Model loaded from {filepath} (pickle format)")
#             return model

#         elif format == 'json':
#             with open(filepath, 'r', encoding='utf-8') as f:
#                 model_data = json.load(f)

#             model = TwiNumberConverter()
#             model.basic_numbers = model_data['basic_numbers']
#             model.tens = model_data['tens']
#             model.multipliers = model_data['multipliers']
#             model.conjunctions = model_data['conjunctions']

#             print(f"✓ Model loaded from {filepath} (JSON format)")
#             return model

#         else:
#             raise ValueError("Format must be 'pickle' or 'json'")


# def convert_digit_to_twi(number: int) -> str:
#     """Convert digit back to Twi"""
#     ones = ['hwee', 'baako', 'mmienu', 'mmiɛnsa', 'ɛnan', 
#             'anum', 'nsia', 'nson', 'nwɔtwe', 'nkron']

#     tens = ['', '', 'aduonu', 'aduasa', 'ɛduanan', 'aduonum',
#             'aduɔsia', 'aduɔson', 'aduɔwɔtwe', 'aduɔnkron']

#     if number == 0:
#         return 'hwee'

#     if number < 10:
#         return ones[number]

#     if number == 10:
#         return 'du'

#     if number < 100:
#         tens_digit = number // 10
#         ones_digit = number % 10
#         result = tens[tens_digit]
#         if ones_digit > 0:
#             result += ' ' + ones[ones_digit]
#         return result

#     if number < 1000:
#         hundreds = number // 100
#         remainder = number % 100
#         result = 'ɔha'
#         if hundreds > 1:
#             result = ones[hundreds] + ' ' + result
#         if remainder > 0:
#             result += ' ne ' + convert_digit_to_twi(remainder)
#         return result

#     if number < 10000:
#         thousands = number // 1000
#         remainder = number % 1000
#         result = 'apem'
#         if thousands > 1:
#             result = ones[thousands] + ' ' + result
#         if remainder > 0:
#             result += ' ' + convert_digit_to_twi(remainder)
#         return result

#     return f"Number too large (max: 9999)"


# converter.py
import re
from typing import Union, List, Tuple
import json
import pickle

class TwiNumberConverter:
    """
    A model to identify and convert Twi numbers to digits.
    Supports numbers from 0 to millions.
    Intelligently detects concatenated numbers.
    """

    def __init__(self):
        # Basic numbers (0-10)
        self.basic_numbers = {
            'hwee': 0,
            'hwɛ': 0,
            'baako': 1,
            'mmienu': 2,
            'mmiɛnsa': 3,
            'mmiensa': 3,
            'miɛnsa': 3,
            'miensa': 3,
            'ɛnan': 4,
            'enum': 4,
            'anum': 5,
            'nsia': 6,
            'nson': 7,
            'nwɔtwe': 8,
            'nwotwe': 8,
            'nkron': 9,
            'du': 10,
            'ɔbaako': 1,
            'mmaanu': 2,
            'nan': 4,
            'nnan': 4,
            'num': 5,
            'nnum': 5,
        }

        # Tens (10-90)
        self.tens = {
            'du': 10,
            'aduonu': 20,
            'aduasa': 30,
            'ɛduanan': 40,
            'aduonum': 50,
            'aduɔsia': 60,
            'aduosia': 60,
            'aduɔson': 70,
            'aduoson': 70,
            'aduɔwɔtwe': 80,
            'aduowotwe': 80,
            'aduɔnkron': 90,
            'aduonkron': 90,
            'aduanan': 40,
        }

        # Multipliers
        self.multipliers = {
            'ɔha': 100,
            'oha': 100,
            'apem': 1000,
            'ɔpem du': 10000,
            'apem du': 10000,
            'mpem du': 10000,
            'ɔpedu': 10000,
            'ɔpem ɔha': 100000,
            'apem ɔha': 100000,
            'mpem ɔha': 100000,
            'ɔpepem': 1000000,
            'ɔpepem du': 10000000,
            'ɔpepem ɔha': 100000000,
             'ɔpepepem': 1000000000,
            
        }

        # Conjunctions
        self.conjunctions = ['ne', 'na']
        
        # Teens (11-19)
        self.teens = {
            'dubaako': 11,
            'dummienu': 12,
            'dummiɛnsa': 13,
            'dummiensa': 13,
            'dunnan': 14,
            'dunnum': 15,
            'dunsia': 16,
            'dunson': 17,
            'dunso': 17,   # ASR variant (drops final n)
            'dunwɔtwe': 18,
            'dunwotwe': 18,
            'dunkron': 19,
        }

    def normalize_text(self, text: str) -> str:
        """Normalize input text for processing"""
        text = text.lower().strip()
        text = re.sub(r'\s+', ' ', text)
        return text

    def split_concatenated_numbers(self, text: str) -> str:
        """
        Split concatenated Twi numbers using a greedy matching approach.
        
        Scans left-to-right, finding the longest matching number word at each position,
        and adds spaces between consecutive number words.
        """
        # Build list of all number words, sorted longest first
        all_words = set(
            list(self.teens.keys()) + 
            list(self.tens.keys()) + 
            list(self.basic_numbers.keys()) + 
            list(self.multipliers.keys())
        )
        sorted_words = sorted(all_words, key=len, reverse=True)
        
        result = []
        i = 0
        last_was_number = False
        
        while i < len(text):
            # Skip whitespace
            if text[i].isspace():
                result.append(text[i])
                i += 1
                last_was_number = False
                continue
            
            # Try to match a number word at this position
            found_match = False
            
            for word in sorted_words:
                if text[i:i+len(word)].lower() == word:
                    # Found a number word
                    if last_was_number and result and result[-1] != ' ':
                        # Add space before this number word
                        result.append(' ')
                    
                    result.append(text[i:i+len(word)])  # Preserve original case
                    i += len(word)
                    last_was_number = True
                    found_match = True
                    break
            
            if not found_match:
                # Not a number word
                result.append(text[i])
                i += 1
                last_was_number = False
        
        return ''.join(result)

    def is_twi_number(self, text: str) -> bool:
        """Check if text contains Twi numbers"""
        text = self.normalize_text(text)
        words = text.split()

        all_dicts = {**self.basic_numbers, **self.tens, **self.multipliers, **self.teens}

        for word in words:
            if word in all_dicts or word in self.conjunctions:
                return True
        return False

    def parse_compound_number(self, text: str) -> int:
        """Parse compound Twi numbers"""
        text = self.normalize_text(text)
        text = self.split_concatenated_numbers(text)
        words = text.split()

        total = 0
        current = 0

        i = 0
        while i < len(words):
            word = words[i]

            if word in self.conjunctions:
                i += 1
                continue

            if word in self.teens:
                current += self.teens[word]

            elif word in self.basic_numbers:
                current += self.basic_numbers[word]

            elif word in self.tens:
                current += self.tens[word]

            elif word in self.multipliers:
                multiplier = self.multipliers[word]

                if current == 0:
                    current = 1

                current *= multiplier
                total += current
                current = 0

            i += 1

        total += current
        return total

    def convert_to_digit(self, text: str) -> Union[int, None]:
        """Convert Twi number text to digit"""
        if not self.is_twi_number(text):
            return None

        try:
            return self.parse_compound_number(text)
        except Exception as e:
            print(f"Error converting '{text}': {e}")
            return None

    def extract_numbers(self, text: str) -> List[Tuple[str, int]]:
        """
        Extract all Twi numbers from text and convert them.
        Automatically detects whether splitting is needed.
        
        Strategy:
        1. First try extracting without splitting (handles normal spaced text)
        2. If no results or low confidence, try with splitting (handles concatenated)
        3. Return the best results
        """
        text = self.normalize_text(text)
        
        # STEP 1: Try extraction WITHOUT splitting first
        results_no_split = self._extract_from_text(text)
        
        # STEP 2: Try extraction WITH splitting
        split_text = self.split_concatenated_numbers(text)
        results_with_split = self._extract_from_text(split_text, original_text=text)
        
        # STEP 3: Decide which results to use
        # If splitting found more numbers, or different numbers, use those results
        if len(results_with_split) > len(results_no_split):
            return results_with_split
        elif len(results_with_split) == len(results_no_split):
            # Same count, prefer the one that found larger numbers (likely concatenated)
            sum_no_split = sum(num for _, num in results_no_split)
            sum_with_split = sum(num for _, num in results_with_split)
            return results_with_split if sum_with_split >= sum_no_split else results_no_split
        else:
            return results_no_split

    def _extract_from_text(self, text: str, original_text: str = None) -> List[Tuple[str, int]]:
        """
        Internal method to extract numbers from text.
        
        Args:
            text: The text to search (may be split/normalized)
            original_text: The original unsplit text (for finding original phrases)
        """
        if original_text is None:
            original_text = text
        
        results = []
        
        all_number_words = list(self.basic_numbers.keys()) + \
                        list(self.tens.keys()) + \
                        list(self.multipliers.keys()) + \
                        list(self.teens.keys()) + \
                        self.conjunctions

        pattern = r'\b(' + '|'.join(re.escape(w) for w in all_number_words) + \
                r')(?:\s+(' + '|'.join(re.escape(w) for w in all_number_words) + r'))*\b'

        matches = re.finditer(pattern, text)

        for match in matches:
            number_text_split = match.group(0)
            digit = self.convert_to_digit(number_text_split)
            
            if digit is not None:
                # Find original version in original text
                number_text_concat = number_text_split.replace(' ', '')
                
                # Try to find in original text
                if number_text_split in original_text:
                    original = number_text_split
                elif number_text_concat in original_text:
                    original = number_text_concat
                else:
                    original = number_text_split
                
                results.append((original, digit))

        return results

    def save_model(self, filepath: str, format: str = 'pickle'):
        """
        Save the model to disk

        Args:
            filepath: Path where to save the model
            format: 'pickle' or 'json'
        """
        if format == 'pickle':
            with open(filepath, 'wb') as f:
                pickle.dump(self, f)
            print(f"✓ Model saved to {filepath} (pickle format)")

        elif format == 'json':
            model_data = {
                'basic_numbers': self.basic_numbers,
                'tens': self.tens,
                'multipliers': self.multipliers,
                'conjunctions': self.conjunctions,
                'teens': self.teens
            }
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(model_data, f, ensure_ascii=False, indent=2)
            print(f"✓ Model saved to {filepath} (JSON format)")

        else:
            raise ValueError("Format must be 'pickle' or 'json'")

    @staticmethod
    def load_model(filepath: str, format: str = 'pickle'):
        """
        Load the model from disk

        Args:
            filepath: Path to the saved model
            format: 'pickle' or 'json'

        Returns:
            TwiNumberConverter instance
        """
        if format == 'pickle':
            with open(filepath, 'rb') as f:
                model = pickle.load(f)
            print(f"✓ Model loaded from {filepath} (pickle format)")
            return model

        elif format == 'json':
            with open(filepath, 'r', encoding='utf-8') as f:
                model_data = json.load(f)

            model = TwiNumberConverter()
            model.basic_numbers = model_data['basic_numbers']
            model.tens = model_data['tens']
            model.multipliers = model_data['multipliers']
            model.conjunctions = model_data['conjunctions']
            model.teens = model_data.get('teens', {})

            print(f"✓ Model loaded from {filepath} (JSON format)")
            return model

        else:
            raise ValueError("Format must be 'pickle' or 'json'")


def convert_digit_to_twi(number: int) -> str:
    """Convert digit back to Twi"""
    ones = ['hwee', 'baako', 'mmienu', 'mmiɛnsa', 'ɛnan', 
            'anum', 'nsia', 'nson', 'nwɔtwe', 'nkron']

    tens = ['', '', 'aduonu', 'aduasa', 'ɛduanan', 'aduonum',
            'aduɔsia', 'aduɔson', 'aduɔwɔtwe', 'aduɔnkron']
    
    teens = ['du', 'dubaako', 'dummienu', 'dummiɛnsa', 'dunnan',
             'dunnum', 'dunsia', 'dunson', 'dunwɔtwe', 'dunkron']

    if number == 0:
        return 'hwee'

    if number < 10:
        return ones[number]

    if number <= 19:
        return teens[number - 10]

    if number < 100:
        tens_digit = number // 10
        ones_digit = number % 10
        result = tens[tens_digit]
        if ones_digit > 0:
            result += ' ' + ones[ones_digit]
        return result

    if number < 1000:
        hundreds = number // 100
        remainder = number % 100
        result = 'ɔha'
        if hundreds > 1:
            result = ones[hundreds] + ' ' + result
        if remainder > 0:
            result += ' ne ' + convert_digit_to_twi(remainder)
        return result

    if number < 10000:
        thousands = number // 1000
        remainder = number % 1000
        result = 'apem'
        if thousands > 1:
            result = ones[thousands] + ' ' + result
        if remainder > 0:
            result += ' ' + convert_digit_to_twi(remainder)
        return result

    return f"Number too large (max: 9999)"