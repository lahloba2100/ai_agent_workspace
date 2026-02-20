def add(x, y):
    return x + y

def subtract(x, y):
    return x - y

def multiply(x, y):
    return x * y

def divide(x, y):
    if y == 0:
        return "خطأ: القسمة على الصفر غير مسموح بها"
    else:
        return x / y

print("اختر عملية الحساب:")
print("1. إضافة")
print("2. طرح")
print("3. ضرب")
print("4. قسمة")

while True:
    choice = input("أدخل رقم العملية (1/2/3/4): ")

    if choice in ['1', '2', '3', '4']:
        try:
            num1 = float(input("أدخل الرقم الأول: "))
            num2 = float(input("أدخل الرقم الثاني: "))
        except ValueError:
            print("خطأ: يرجى إدخال رقم صحيح.")
            continue

        if choice == '1':
            print(f"{num1} + {num2} = {add(num1, num2)}")

        elif choice == '2':
            print(f"{num1} - {num2} = {subtract(num1, num2)}")

        elif choice == '3':
            print(f"{num1} * {num2} = {multiply(num1, num2)}")

        elif choice == '4':
            result = divide(num1, num2)
            print(f"{num1} / {num2} = {result}")

    else:
        print("خطأ: أدخل رقم صحيح.")

    next_calculation = input("هل تريد إجراء حساب آخر؟ (نعم/لا): ")
    if next_calculation.lower() != 'نعم':
        break