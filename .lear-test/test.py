text = "tsdts"
a = 23
b = 42
c = 0
boolds = True
if c and boolds:
    print(a + b * b)
else:
    print(b - a)

l = ['Asd', 'bbb', 'ccc']
for it in l:
    print(it)    

while c < 5:
    print("C = ", c)
    c+=1
l.extend(["daa", "da"])
l.append("fsdf")
for it in l:
    print(it)

def greet(name = "gdfg"):
    return f"Hello, {name}"
print(greet("HHHHHHH"))

sqruare = lambda x:x**2

try:
    val = int(input("Enter: "))
    result = 10 / val
except ZeroDivisionError:
    print("You cant division at zero")
finally:
    print("Alright ok")

class my_Docker:
    ver = 4.0
    def start(self):
        print("Docker started")
        return True

d = my_Docker()
d.start()

with open("t.txt", 'r') as file:
    g = file.read()
    print(g)

h = file.read()
print(h)