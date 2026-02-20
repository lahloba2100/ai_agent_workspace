import tkinter as tk
from tkinter import messagebox
import math

class RoyalCalculator:
    def __init__(self, root):
        self.root = root
        self.root.title("الحاسبة الملكية - Royal Calc")
        self.root.geometry("350x500")
        self.root.resizable(False, False)
        # اللون الأسود الملكي
        self.bg_color = "#000000" 
        self.accent_color = "#1a1a1a"
        self.root.configure(bg=self.bg_color)

        self.expression = ""
        self.input_text = tk.StringVar()

        # شاشة العرض
        display_frame = tk.Frame(self.root, width=350, height=100, bd=0, bg=self.bg_color)
        display_frame.pack(side=tk.TOP, pady=20)

        input_field = tk.Entry(display_frame, font=('Segoe UI', 32, 'bold'), textvariable=self.input_text, 
                              width=14, bg=self.bg_color, fg="#ffffff", bd=0, justify=tk.RIGHT, insertbackground='white')
        input_field.pack(padx=10, ipady=20)

        # حاوية الأزرار
        btns_frame = tk.Frame(self.root, bg=self.bg_color)
        btns_frame.pack()

        # تخطيط الأزرار: الأرقام والعمليات والجذر التربيعي
        buttons = [
            ['C', '√', '/', '*'],
            ['7', '8', '9', '-'],
            ['4', '5', '6', '+'],
            ['1', '2', '3', '='],
            ['0', '.', '']
        ]

        for r, row in enumerate(buttons):
            for c, char in enumerate(row):
                if char == '': continue
                
                cmd = lambda x=char: self.on_click(x)
                
                # ألوان الأزرار
                b_bg = self.accent_color
                b_fg = "#ffffff"
                if char in ['/', '*', '-', '+', '√']:
                    b_bg = "#333333"
                elif char == '=':
                    b_bg = "#f59e0b" # لون ذهبي للنتيجة
                    b_fg = "#000000"
                elif char == 'C':
                    b_bg = "#991b1b"

                btn = tk.Button(btns_frame, text=char, width=5, height=2, font=('Segoe UI', 14, 'bold'),
                               bg=b_bg, fg=b_fg, bd=0, cursor="hand2", command=cmd,
                               activebackground="#444444", activeforeground="white")
                
                # جعل زر يساوي وزر الصفر يأخذان مساحات أكبر إذا لزم الأمر
                if char == '=':
                    btn.grid(row=r, column=c, rowspan=2, sticky="nsew", padx=4, pady=4)
                elif char == '0':
                    btn.grid(row=r, column=c, columnspan=2, sticky="nsew", padx=4, pady=4)
                elif char == '.':
                    btn.grid(row=r, column=c+1, sticky="nsew", padx=4, pady=4)
                else:
                    btn.grid(row=r, column=c, padx=4, pady=4)

    def on_click(self, char):
        if char == 'C':
            self.expression = ""
        elif char == '√':
            try:
                if self.expression:
                    res = math.sqrt(float(eval(self.expression)))
                    self.expression = str(res)
                else:
                    self.expression = ""
            except Exception:
                messagebox.showerror("خطأ", "عملية غير صالحة")
                self.expression = ""
        elif char == '=':
            try:
                self.expression = str(eval(self.expression))
            except Exception:
                messagebox.showerror("خطأ", "عملية غير صالحة")
                self.expression = ""
        else:
            self.expression += str(char)
        
        self.input_text.set(self.expression)

if __name__ == "__main__":
    root = tk.Tk()
    RoyalCalculator(root)
    root.mainloop()