# Coconut Tutorial

```{contents}
---
local:
---
```

## Introduction

Welcome to the tutorial for the [Coconut Programming Language](http://coconut-lang.org/)! Coconut is a **functional programming language** that **compiles to [Python](https://www.python.org/)**. Since **all valid Python is valid Coconut**, Coconut is a strict extension of Python meant to bring modern functional programming features to Python.

**Coconut code runs the same on any Python version**, meaning that even if you just use Coconut to write pure Python, you no longer have to worry about any core Python version differences: Coconut can backport almost all modern Python features as far back as Python 2.6.

Coconut was first released in 2015 and continues to be maintained over 10 years later. In the age of [Claude Code](https://claude.ai/code), Coconut's design philosophy is to ensure that, when Claude writes Coconut, it is beautiful and elegant, with features such as [`--pure` mode](./DOCS.md#pure-mode) to enforce strong functional programming norms on AI-written Coconut.

What does that look like? Here's a small program that adds up the areas of some shapes, using a few of the features that you'll learn in this tutorial:
```coconut
union Shape:
    data Circle(radius)
    data Rect(width, height)

case def area:
    case(Circle(r)) = 3.14 * r**2
    case(Rect(w, h)) = w * h

[Circle(1), Rect(2, 5)] |> map$(area) |> sum |> print  # 13.14
```
A `Shape` is either a `Circle` or a `Rect`, `area` has one case for each of them, and the last line maps `area` over a list of shapes, sums the results, and prints the sum. Coconut also has destructuring assignment, partial application and function composition, lazy lists and infinite iterators, tail call optimization, `None`-aware operators, and more, and it works with the Python tools that you already use, such as type checkers, pytest, and Jupyter.

### How to Use This Tutorial

You need to know Python for this tutorial, but you don't need to know anything about functional programming. (If you do already know a functional language, such as Haskell, F#, or Elixir, [this table](./DOCS.md#coming-from-another-functional-language) shows how to write what you're used to in Coconut.) After [setting up Coconut](#starting-out), most of the tutorial is a series of case studies, each of which shows how to use Coconut to solve a particular problem. They build on each other, so it's best to go through them in order. If you want to add Coconut to a project that you already have, see [Using Coconut in a Project](#using-coconut-in-a-project).

The best way to follow along is to run each example yourself, either by pasting it into the Coconut interpreter (which we'll set up in a moment) or by putting it in a `.coco` file. The comments after `print`s show what gets printed. A comment like `# TypeError` means that the line raises that error, which stops whatever comes after it, so those lines are always the last ones of an example.

Along the way, you'll see sections marked **Your turn**. Those are exercises for you to try on your own before looking at the solution, which you can show by clicking on it.

_Want to run the examples without installing anything? Try the <a href="https://coconut.readthedocs.io/en/master/interactive.html">interactive version of this tutorial</a>, where you can edit and run every example right in your browser._

_Some of this tutorial's exercises were adapted from the interactive Coconut tutorial written by Thomas Dickstein, Nma Mbeledogu, Maya Minier, Anthony Seto, and Parnika Sharma._

### Installation

To install Coconut, [install Python](https://www.python.org/downloads/), open a command-line prompt, and enter
```
pip install coconut
```
To check that it worked, enter
```
coconut -h
```
which should display Coconut's command-line help.

_Note: If that doesn't work, try the debugging steps in the [installation section of Coconut's documentation](./DOCS.md#installation). If you're still having trouble, or if anything else in this tutorial doesn't work for you, feel free to [raise an issue on GitHub](https://github.com/evhub/coconut/issues/new)!_

## Starting Out

### Using the Interpreter

Now that you've got Coconut installed, the obvious first thing to do is to play around with it. To launch the Coconut interpreter, just go to the command line and type
```
coconut
```
and you should see something like
```
Coconut Interpreter vX.X.X (Python X.X):
(enter 'exit()' or press Ctrl-D to end)
>>>
```
which is Coconut's way of telling you you're ready to start entering code for it to evaluate. So let's do that!

Since all valid Python is valid Coconut, you already know a good deal of Coconut's syntax, and you can use all of Python's standard library, and any other Python package, just like you're used to. To see that, let's try entering some basic Python into the Coconut interpreter:
```coconut_pycon
>>> "hello, world!"
'hello, world!'
>>> 1 + 1
2
```

Now for something that isn't Python. One of Coconut's most commonly-used features is the pipe operator `|>`, which passes the value on its left into the function on its right. So `x |> f` is just `f(x)`, but it lets you write a series of function calls in the order that they actually happen, rather than inside-out. For example, here's some Python that adds up the even numbers below 10:
```coconut_python
print(sum(filter(lambda x: x % 2 == 0, range(10))))
```
and here's the same thing as a Coconut pipeline:
```coconut
range(10) |> filter$(x => x % 2 == 0) |> sum |> print  # 20
```
Read it left to right: take `range(10)`, filter it down to the even numbers, sum those, and print the result. There are two other new things here that you'll use all the time:

- `x => x % 2 == 0` is a **lambda**, exactly like Python's `lambda x: x % 2 == 0`, but shorter. With more than one argument, it's `(x, y) => x + y`.
- `filter$(...)` is **partial application**. `filter` takes two arguments, a function and an iterable. Putting a `$` before the parentheses means "don't call this yet": `filter$(f)` is a new function that still needs the iterable, and calling it with `xs` gives you `filter(f, xs)`. That's what lets us pipe the iterable in.

**Your turn:** write a pipeline that prints the squares of the numbers from 1 to 5 as a list, i.e. `[1, 4, 9, 16, 25]`. _Hint: start with `range(1, 6)`, use `map`, and turn the result into a `list` before you print it._

<details>
<summary>Show solution</summary>

```coconut
range(1, 6) |> map$(x => x * x) |> list |> print  # [1, 4, 9, 16, 25]
```

</details>

### Writing and Running Files

The interpreter is great for trying things out, but for anything larger, you'll want to put your code in a file. The file extension for Coconut source files is `.coco`, so let's create a new file called `hello_world.coco` with this in it:
```coconut
"hello, world!" |> print
```
To run it, `cd` into the directory you put it in, and enter
```
coconut-run hello_world.coco
```
which should print `hello, world!`. `coconut-run` is to Coconut files what the `python` command is to Python files. (Running `python hello_world.coco` gives you a `SyntaxError`, since Python doesn't know what `|>` means.)

What `coconut-run` does is compile your code to Python and then run that. You can also compile it yourself, with
```
coconut hello_world.coco
```
which should give the output
```
Compiling         hello_world.coco ...
Compiled to       hello_world.py .
```
and put a new `hello_world.py` file next to `hello_world.coco`. That's an ordinary Python file, which anyone can run with
```
python hello_world.py
```
even if they don't have Coconut installed. Most of what's in it is Coconut's built-ins, with your compiled code at the end. When you want to change your program, always edit the `.coco` file, not the `.py` file, and then compile it again.

_Note: For new code, we recommend compiling with `coconut --strict`, which turns Coconut's warnings into errors and enables extra style checks. See [Checking Your Code](#checking-your-code) for how to turn it on for a whole project, and `coconut -h` for all of the other options._

### Setting Up Your Editor

Coconut comes with a [language server](./DOCS.md#language-server), which shows you errors as you type, completes names, shows documentation when you hover over something, and formats your code. To install it, enter
```
pip install "coconut[lsp]"
```
and then set up your editor to use it:

- In VS Code, install the [Coconut extension](https://marketplace.visualstudio.com/items?itemName=evhub.coconut).
- In Sublime Text, install the [Coconut package](https://packagecontrol.io/packages/Coconut).
- In Neovim, Emacs, Helix, a JetBrains IDE, or anything else that supports language servers, see [the documentation](./DOCS.md#language-server) for what to add to your configuration.

### When Something Goes Wrong

If there's a syntax error in your code, Coconut won't compile it, and will show you where the problem is (or where all of them are, if there are several):
```
CoconutParseError: expected an expression after '+' (line 1 in 'average.coco')
  def average(xs) = sum(xs) +
                            ~^
```
When it compiles your code (which `coconut-run` only does if you've changed it since you last ran it), Coconut also warns you about code that's probably a mistake, often along with what to write instead:
```
CoconutSyntaxWarning: found undefined name 'avrage' (use explicit '\avrage' syntax to bypass) (add '# NOQA' to suppress) (line 3 in 'average.coco')
  [1, 2, 3] |> avrage |> print
               ^~~~~~/
```
If your code raises an error while it's running, `coconut-run` shows you a normal Python traceback, with lines of the compiled Python in it. Under each of those, after `compiled from`, is the line of your Coconut code that it came from, which is the one to look at:
```
    (print)((average)([]))  #3: [] |> average |> print
            ~~~~~~~~~^^^^
    compiled from "average.coco", line 3:
      [] |> average |> print
```
(If you run the compiled file with `python` instead, you only see the compiled lines, each of which ends with the number of the Coconut line that it came from.)

Here are two mistakes that almost everyone makes at first:

- **Leaving out the `$`.** `[1, 2, 3] |> map(x => x * x)` calls `map(x => x * x)` right away, without the list, which gives you `TypeError: map() must have at least two arguments`. What you want is `map$(x => x * x)`.
- **Leaving out the `list`.** If you enter `[1, 2, 3] |> map$(x => x * x)`, you get something like `map(<function <lambda>>, [1, 2, 3])` instead of `[1, 4, 9]`. As in Python, `map` and `filter` are lazy: they don't compute anything until something asks for the results. Add `|> list` to the end of a pipeline to get a list.

### Using Coconut in a Project

_This section is about using Coconut in programs with more than one file, including ones that already have Python code in them. If you're just here to learn the language for now, feel free to skip ahead to the [first case study](#case-study-1-factorial) and come back to this later._

Since compiled Coconut is just Python, Coconut and Python files can import each other, so you can start using Coconut in an existing Python project one file at a time. For example, say that you have a Coconut file `stats.coco` with
```coconut
def mean(xs) = sum(xs) / len(xs)
```
and, next to it, a Python file `app.py` with
```coconut_python
from stats import mean

print(mean([1, 2, 3]))
```
To compile all the Coconut files in a directory (and in the directories inside of it), pass the directory to `coconut`, here `.` for the current one:
```
coconut .
python app.py
```
That compiles `stats.coco` to `stats.py`, so then `app.py` can import it like any other Python module, and prints `2.0`. It also creates a file called `__coconut__.py` with Coconut's built-ins in it, which all of the compiled files import, so that they don't each need their own copy.

You don't have to run `coconut .` every time you change something, though. Either
- add `--watch`, as in `coconut . --watch`, which keeps running and recompiles each file whenever you save it (this needs `pip install "coconut[watch]"`), or
- turn on [automatic compilation](./DOCS.md#automatic-compilation), so that Python can import `.coco` files directly, by putting `import coconut.api` at the top of the Python file that you run, or by running `coconut --site-install` once to turn it on everywhere. (`coconut-run` always turns it on, so files that you run with it can import other Coconut files without any setup.)

To write tests, use [pytest](https://docs.pytest.org/) with [Coconut's plugin](./DOCS.md#pytest-support). Put your tests in a file with a name that starts with `test_`, just as you would in Python, such as `test_stats.coco`:
```coconut
from stats import mean

def test_mean():
    assert mean([1, 2, 3]) == 2
    assert [5] |> mean == 5
```
Then `pytest -p coconut.pytest_plugin` finds, compiles, and runs them. If a test fails, pytest shows you the Coconut code that failed. (To be able to run just `pytest`, put `pytest_plugins = ["coconut.pytest_plugin"]` in a file called `conftest.py`.)

To move an existing Python project to Coconut, see [moving a Python project to Coconut](./DOCS.md#moving-a-python-project-to-coconut), which goes through setting up its type checker, tests, and version control too. When you're ready to publish your project, see [publishing a library](./DOCS.md#publishing-a-library) for how to have it compiled whenever it's built. The people who install it won't need Coconut.

### Using IPython/Jupyter

Coconut has [built-in IPython/Jupyter support](./DOCS.md#ipythonjupyter-support), which needs `pip install "coconut[jupyter]"`. To launch a Jupyter notebook with Coconut, just enter the command
```
coconut --jupyter notebook
```
or, for a Jupyter console, `coconut --jupyter console`. In a Python notebook, you can also use Coconut in single cells, by running `%load_ext coconut` and then starting a cell with `%%coconut`.

## Case Study 1: `factorial`

In the first case study we will be defining a `factorial` function, that is, a function that computes `n!` where `n` is an integer `>= 0`. This is somewhat of a toy example, since Python can fairly easily do this, but it will serve as a good showcase of some of the basic features of Coconut and how they can be used to great effect.

There are many different ways to write `factorial`. We'll start with one that you might write in Python, and work our way to how you'd write it in Coconut.

### Imperative Method

The imperative approach is the way you'd write `factorial` in a language like C. Imperative approaches involve lots of state change, where variables are regularly modified and loops are liberally used. In Coconut, the imperative approach to the `factorial` problem looks like this:
```coconut
def factorial(n):
    """Compute n! where n is an integer >= 0."""
    if n `isinstance` int and n >= 0:
        acc = 1
        for x in range(1, n+1):
            acc *= x
        return acc
    else:
        raise TypeError("the argument to factorial must be an integer >= 0")

# Test cases:
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
-1 |> factorial |> print  # TypeError
```

Try pasting all of that into the interpreter and pressing Enter. You should get `1`, then `6`, and then a `TypeError`.

Coconut can't improve this version very much, since it's all state and loops. It does use one new feature, though: any function can be put in-between its two arguments by surrounding it in backticks, so `` n `isinstance` int `` is just `isinstance(n, int)`.

### Recursive Method

The recursive approach avoids changing any variables, by calling the function again with a new value instead. Here's the recursive approach to the `factorial` problem in Coconut:
```coconut
def factorial(n):
    """Compute n! where n is an integer >= 0."""
    match n:
        case 0:
            return 1
        case int() if n > 0:
            return n * factorial(n-1)
    else:
        raise TypeError("the argument to factorial must be an integer >= 0")

# Test cases:
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
-1 |> factorial |> print  # TypeError
```

This uses **pattern-matching**, which is one of Coconut's most powerful features. You may have seen `match` statements in Python, where they've existed since Python 3.10, and Coconut's work the same way, on any version of Python. Each `case` has a _pattern_, and the cases are tried in order until one of them matches the value after `match`:
- `0` is a pattern that only matches `0`.
- `int()` is a pattern that matches any `int`. The `if n > 0` after it is a _guard_: the case only matches if the condition is also true.
- The `else` after the whole block runs if none of the cases matched. (That's one thing that Coconut adds. In Python, you'd write a last `case _:`, since `_` matches anything, which works in Coconut too.)

Patterns don't just check values, they can also take them apart and give names to the parts. In fact, it's helpful to think of pattern-matching as a powerful kind of _assignment_, and in Coconut, you can use patterns to assign variables anywhere:
```coconut
[first] + rest = [1, 2, 3, 4]
(first, rest) |> print  # (1, [2, 3, 4])
```
The pattern `[first] + rest` matches a list with at least one item, and assigns the first item to `first` and a list of all of the others to `rest`. This is called _destructuring assignment_. If the value doesn't match the pattern, you get a `MatchError`:
```coconut
[first] + rest = []  # MatchError
```

### `case def` Method

Many functions, like this one, do nothing but match their arguments against some patterns, and doing that with a `match` block takes three levels of indentation. That's what [`case def`](./DOCS.md#case-functions) is for. It defines a function as a series of cases, each of which gives the patterns to match the function's arguments against:
```coconut
case def factorial:
    """Compute n! where n is an integer >= 0."""
    case(0) = 1
    case(int() as n if n > 0) = n * factorial(n-1)

# Test cases:
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
-1 |> factorial |> print  # MatchError
```
When the function is called, the cases are tried in order, just like in a `match` block. There are two more new things here:

First, since there's no `def factorial(n)` to name the argument anymore, the second case has to do that itself. `int() as n` matches anything that `int()` does, and assigns it to `n`.

Second, the cases have an `=` instead of a `:`. In Coconut, any function (or case) can be defined with an `=`, in which case its body is an expression whose value is returned, so there's no need for a `return`. This works for a normal `def` too, as in `def double(x) = x * 2`. If you need more than one line, the `=` can also be followed by an indented block, the last line of which is the value to return.

If none of the cases match, the function raises a `MatchError`, so we also didn't need to raise a `TypeError` ourselves.

**Your turn:** say you're writing software for a recycling facility, which needs to know which bin each item goes in: `"aluminum"` goes in the `"metal"` bin, `"paper"` and `"cardboard"` go in the `"paper"` bin, `"plastic"` goes in the `"plastic"` bin, and anything else isn't recyclable. Write a `case def` function `bin_for` that returns the right bin for an item (or raises a `ValueError` for anything that isn't recyclable), then use it to count how many items go in each bin:
```coconut
items = ["aluminum", "plastic", "plastic", "paper", "plastic", "aluminum", "cardboard"]

# Test cases:
items |> map$(bin_for) |> multiset |> print  # multiset({'plastic': 3, 'metal': 2, 'paper': 2})
bin_for("banana peel")  # ValueError
```
_Hint: in a pattern, `"paper" | "cardboard"` matches either `"paper"` or `"cardboard"`. A last case like `case(item):`, with a `:` and a block of normal statements, matches anything that the cases before it didn't._

<details>
<summary>Show solution</summary>

```coconut
case def bin_for:
    """Get the recycling bin that item goes in."""
    case("aluminum") = "metal"
    case("paper" | "cardboard") = "paper"
    case("plastic") = "plastic"
    case(item):
        raise ValueError(f"not recyclable: {item!r}")
```
We didn't need to keep any counts ourselves: `map$(bin_for)` turns the items into bins, and Coconut's built-in [`multiset`](./DOCS.md#multiset) (a [`collections.Counter`](https://docs.python.org/3/library/collections.html#collections.Counter) that also supports set operations) does the counting.

</details>

### Tail Calls

Recursion has a problem in Python: each call that hasn't returned yet takes up space on the stack, so if you try `factorial(10_000)`, you'll get a `RecursionError`.

Coconut has a solution for this, which is called _tail call optimization_. If the very last thing that a function does is return the result of another call (a _tail call_), then Coconut doesn't keep the first function on the stack while the other one runs. That happens automatically, but our `factorial` doesn't have a tail call: after `factorial(n-1)` returns, it still has to multiply the result by `n`. We can fix that by passing the product so far along as a second argument, usually called an _accumulator_:
```coconut
recursive def factorial(n, acc=1):
    """Compute n! where n is an integer >= 0."""
    match n:
        case 0:
            return acc
        case int() if n > 0:
            return factorial(n-1, acc*n)
    else:
        raise TypeError("the argument to factorial must be an integer >= 0")

# Test cases:
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
10_000 |> factorial |> .bit_length() |> print  # 118459
-1 |> factorial |> print  # TypeError
```

The `recursive` in front of `def` is optional. It asks Coconut to check that all of the function's calls to itself really are tail calls. If we'd left in `n * factorial(n-1)`, we'd get an error when compiling it, rather than a `RecursionError` once somebody uses a large `n`. (`.bit_length()` with nothing before the `.` is a function that calls that method on its argument, which is used here because the number itself has over 35,000 digits.)

### Iterative Method

The other main functional approach is the iterative one. Iterative approaches avoid state change and loops by using _higher-order functions_, those that take other functions as their arguments, like `map` and `reduce`, to abstract out the basic operations being performed. In Coconut, the iterative approach to the `factorial` problem is:
```coconut
case def factorial:
    """Compute n! where n is an integer >= 0."""
    case(0) = 1
    case(int() as n if n > 0) = range(1, n+1) |> reduce$(*)

# Test cases:
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
-1 |> factorial |> print  # MatchError
```

Let's break down `range(1, n+1) |> reduce$(*)`. First, `range` gives us all the numbers that need to be multiplied together. Then, those are piped into `reduce$(*)`, which does that multiplication. But how? What is `reduce$(*)`?

We'll start with `reduce`, which is Python's `functools.reduce`, though in Coconut you don't have to import it. `reduce(f, xs)` combines all the items in `xs` into one value, by calling `f` on the first two, then on the result of that and the third, and so on:
```coconut
reduce(f, [a, b, c, d]) == f(f(f(a, b), c), d)
```

Next, `(*)`. In Coconut, putting parentheses around any operator gives you that operator as a function, so `(*)` is equivalent to `(x, y) => x * y`. You can also fill in one side of the operator, as in `(.*2)`, which is equivalent to `x => x * 2`, or `(2*.)`, which is equivalent to `x => 2 * x`.

Finally, the `$` is partial application, just like in `filter$(...)` from before. (Strictly speaking, that should be `reduce$((*))`, but when an operator function is the only argument, you can leave out the extra parentheses.) So `reduce$(*)` is a function that multiplies together all of the numbers that it's given.

_You can also partially apply arguments other than the first ones, using `?` in place of the missing arguments, as in `to_binary = int$(?, 2)`._

By supplying the tools we used here, pipelines (`|>`), partial application (`$`), operator functions (`(*)`), and higher-order functions (`reduce`), Coconut lets you do this sort of functional programming cleanly, neatly, and easily.

## Case Study 2: `quick_sort`

In the second case study, we will be implementing the [quick sort algorithm](https://en.wikipedia.org/wiki/Quicksort). We will implement two versions: first, a `quick_sort` function that takes in a list and outputs a list, and second, a `quick_sort` function that takes in an iterator and outputs an iterator.

### Sorting a Sequence

First up is `quick_sort` for lists. We're going to use a recursive pattern-matching approach—similar to the `case def` version of `factorial` we wrote, with one case for the empty list and one case for everything else. Without further ado, here's our implementation of `quick_sort` for lists:
```coconut
case def quick_sort:
    """Sort the input sequence using the quick sort algorithm."""
    case([]) = []
    case([head] + tail) =
        quick_sort(left) + [head] + quick_sort(right) where:
            left = [x for x in tail if x < head]
            right = [x for x in tail if x >= head]

# Test cases:
[] |> quick_sort |> print  # []
[3] |> quick_sort |> print  # [3]
[0,1,2,3,4] |> quick_sort |> print  # [0, 1, 2, 3, 4]
[4,3,2,1,0] |> quick_sort |> print  # [0, 1, 2, 3, 4]
[3,0,4,2,1] |> quick_sort |> print  # [0, 1, 2, 3, 4]
```

The `[head] + tail` pattern is the same kind of pattern as `[first] + rest` from the last case study. Here, we use it to remove the first item so we can use it as the pivot for splitting the rest of the list.

The new feature here is the `where` statement. In fact, I bet you've already figured out what it does from the code above. `<statement> where:` followed by a block of assignments runs the statement using the variables assigned in the block, which don't exist outside of it.

### Sorting an Iterator

Now it's time to try `quick_sort` for iterators. This time, we're going to be lazily building up an iterator, and we're going to be doing it recursively. Here's the code:
```coconut
def quick_sort(l):
    """Sort the input iterator using the quick sort algorithm."""
    match [head] :: tail in l:
        tail = reiterable(tail)
        yield from quick_sort(left) :: [head] :: quick_sort(right) where:
            left = (x for x in tail if x < head)
            right = (x for x in tail if x >= head)
    # By yielding nothing if the match falls through, we implicitly return an empty iterator.

# Test cases:
[] |> quick_sort |> list |> print  # []
[3] |> quick_sort |> list |> print  # [3]
[0,1,2,3,4] |> quick_sort |> list |> print  # [0, 1, 2, 3, 4]
[4,3,2,1,0] |> quick_sort |> list |> print  # [0, 1, 2, 3, 4]
[3,0,4,2,1] |> quick_sort |> list |> print  # [0, 1, 2, 3, 4]
```
This `quick_sort` uses a few new constructs, so let's go over them.

First, the `::` operator, which appears here both in pattern-matching and by itself. In essence, the `::` operator is a lazy `+` for iterators. On its own, it chains two iterators together, and it does this lazily, not evaluating anything until it's needed, so it can be used for making infinite iterators. In pattern-matching, it does the opposite, matching the beginning of an iterator against a pattern, and assigning the rest of that iterator to a variable.

Which brings us to the second new thing, `match ... in ...`. The notation
```coconut
match <pattern> in <value>:
    <body>
else:
    <else>
```
is shorthand for a `match` block with just one `case`, without the extra level of indentation. As with a `match` block, the `else` is optional.

The third new construct is the [Coconut built-in `reiterable`](./DOCS.md#reiterable). There is a problem in doing functional programming with Python iterators: you can only go through each of them once. But we need to go through `tail` twice, once for `left` and once for `right`. `reiterable` solves this problem by returning an iterable that can be iterated over as many times as you want, yielding the same items each time.

Finally, although it's not a new construct, since it exists in Python, the use of `yield from` here deserves a mention. A function with a `yield` in it returns an iterator over everything that it `yield`s, and `yield from` is just like `yield`, except that instead of yielding a single item, it yields each item of another iterator.

Putting it all together, the function first attempts to split `l` into an initial element and a remaining iterator. If `l` is empty, that match will fail, and the function won't yield anything (that's how the function handles the base case). Otherwise, it yields the items less than the initial element, sorted, then the initial element, and then the items greater than or equal to the initial element, sorted.

This approach has two advantages over a classical imperative one. First, it's easier to read, since it describes _what_ `quick_sort` is instead of _how_ it moves items around. Second, it's _lazy:_ it won't sort any more than it needs to. If you only ask for the smallest item, then only the parts to the left of each pivot ever get sorted. In a later case study, we'll see how being lazy even lets you work with _infinite_ iterators just like finite ones.

## Case Study 3: `vector` Part I

In the next case study, we'll be doing something slightly different—instead of defining a function, we'll be creating a type. Specifically, we're going to implement an immutable n-vector that supports all the basic vector operations.

In functional programming, it is often very desirable to define _immutable_ objects, those that can't be changed once created—like Python's strings or tuples. Like strings and tuples, immutable objects are useful for a wide variety of reasons:
- they're easier to reason about, since you can be guaranteed they won't change,
- they can be used as dictionary keys and in sets, if what's in them can be,
- they can safely be shared, even between threads, without copying them,
- and when combined with pattern-matching, they can be used as what are called _algebraic data types_ to build up and then match against large, complicated data structures very easily.

### 2-Vector

Coconut's `data` statement brings the power and utility of _immutable, algebraic data types_ to Python, and it is this that we will be using to construct our `vector` type. To demonstrate the syntax of `data` statements, we'll start by defining a simple 2-vector. Our vector will have one special method `__abs__` which will compute the vector's magnitude, defined as the square root of the sum of the squares of the elements. Here's our 2-vector:
```coconut
data vector2(x, y):
    """Immutable 2-vector."""
    def __abs__(self) =
        """Return the magnitude of the 2-vector."""
        (self.x**2 + self.y**2)**0.5

# Test cases:
vector2(1, 2) |> print  # vector2(x=1, y=2)
vector2(3, 4) |> abs |> print  # 5.0
vector2(1, 2) |> fmap$(x => x*2) |> print  # vector2(x=2, y=4)
v = vector2(2, 3)
v.x = 7  # AttributeError
```

A `data` statement looks just like a `class`, except that instead of the classes to inherit from, the parentheses have the names of the type's fields, in the order that the constructor should take them. In this case, `vector2` is a data type with two fields, `x` and `y`, and one method, `__abs__`. As the test cases show, we can then create, print, but _not modify_ instances of `vector2`.

One other thing to call attention to here is the use of the [Coconut built-in `fmap`](./DOCS.md#fmap). `fmap` is like `map`, except that it gives you back the same type that you gave it: mapping over a `vector2` with `fmap` gives you a `vector2`, whereas `map` would give you an iterator. (`fmap` works for lists, tuples, strings, dictionaries, and so on, too.)

Since we can't modify a `vector2`, the way to "change" one is to make an updated copy. Coconut's [update sections](./DOCS.md#update-sections) make that easy: `(.x = 7)` is a function that returns a copy of whatever it's called on with `x` set to `7`, and `(.x += 1)` returns one with `x` increased by `1`:
```coconut
v |> (.x = 7) |> print  # vector2(x=7, y=3)
v |> (.x += 1) |> (.y *= 2) |> print  # vector2(x=3, y=6)
v |> print  # vector2(x=2, y=3)
```

### n-Vector Constructor

Now that we've got the 2-vector under our belt, let's move back to our original, more complicated problem: n-vectors, that is, vectors of arbitrary length. We're going to try to make our n-vector support all the basic vector operations, but we'll start out with just the `data` definition and the constructor:
```coconut
data vector(*pts):
    """Immutable n-vector."""
    case def __new__:
        """Create a new vector from the given pts."""
        case(cls, v `isinstance` vector) = v  # vector(v) where v is a vector should return v
        case(cls, *pts) = pts |*> makedata$(cls)  # accesses base constructor

# Test cases:
vector(1, 2, 3) |> print  # vector(*pts=(1, 2, 3))
vector(4, 5) |> vector |> print  # vector(*pts=(4, 5))
```

Usually, a `data` type doesn't need a constructor, since it already has one that takes its fields (here, with `*pts`, any number of arguments, which become the one field `pts`). We only need our own because we want `vector(v)` to just return `v` if `v` is already a `vector`. Since `data` types are immutable, that can't be done with `__init__`, which runs once the object has already been created. Instead, we define `__new__`, which takes the class as its first argument, and has to return the new object. To create it, we use the [Coconut built-in `makedata`](./DOCS.md#makedata), which takes a data type and the values of its fields.

As you can see, a method can be a `case def` like any other function. Its first argument, here the class `cls`, has to be in each of its cases. The first case checks whether nothing but another `vector` was passed, in which case it returns that. Otherwise, the second case creates a new `vector` out of the arguments.

One important pitfall that's worth pointing out here: in this case, you must use `` v `isinstance` vector `` rather than `vector() as v`, since, as we'll see in a moment, patterns like `vector()` also match against the fields of a `data` type. `vector()` would only match a _zero-length_ vector, not just any vector.

The other new construct used here is the `|*>`, or star-pipe, operator, which functions exactly like the normal pipe, except that instead of calling the function with one argument, it calls it with as many arguments as there are elements in the sequence passed into it. The difference between `|>` and `|*>` is exactly analogous to the difference between `f(args)` and `f(*args)`.

### n-Vector Methods

Now that we have a constructor for our n-vector, it's time to write its methods. First up is `__abs__`, which should compute the vector's magnitude. This will be slightly more complicated than with the 2-vector, since we have to make it work over an arbitrary number of `pts`. Fortunately, we can use Coconut's pipeline-style programming and partial application to make it simple:
```coconut
    def __abs__(self) =
        """Return the magnitude of the vector."""
        self.pts |> map$(.**2) |> sum |> (.**0.5)
```
That is, square each element, sum them all, then take the square root of the result.

Next up is vector addition. The goal here is to add two vectors of equal length by adding their components. To do this, we're going to make use of Coconut's ability to pattern-match on `data` types, like so:
```coconut
    def __add__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        """Add two vectors together."""
        map((+), self.pts, other_pts) |*> vector
```

The pattern `vector(*other_pts)` looks just like the original `data` declaration, and does the opposite: it only matches a `vector`, and assigns what's in its `pts` field to the variable `other_pts`. As in a `case def`, there's also a guard, which checks that the vectors have the same length. If the pattern or the guard doesn't match, calling the function raises a `MatchError`.

Notice also that, since `__add__` only has one case, we didn't need a `case def` for it: any function definition can use patterns in place of its arguments, which makes it work just like a `case def` with that one case.

Next is vector subtraction, which is just like vector addition, but with `(-)` instead of `(+)`:
```coconut
    def __sub__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        """Subtract one vector from another."""
        map((-), self.pts, other_pts) |*> vector
```

One thing to note here is that unlike the other operator functions, `(-)` can either mean negation or subtraction, depending on how many arguments are passed, 1 for negation, 2 for subtraction. To show this, we'll use the same `(-)` function to implement vector negation, which should simply negate each element:
```coconut
    def __neg__(self) =
        """Retrieve the negative of the vector."""
        self.pts |> map$(-) |*> vector
```

The last method we'll implement is multiplication. This one is a little bit tricky, since mathematically, there are a whole bunch of different ways to multiply vectors. For our purposes, we're just going to look at two: between two vectors of equal length, we want to compute the dot product, defined as the sum of the corresponding elements multiplied together, and between a vector and a scalar, we want to compute the scalar multiple, which is just each element multiplied by that scalar. Here's our implementation:
```coconut
    case def __mul__:
        """Scalar multiplication and dot product."""
        case(self, vector(*other_pts)) =
            assert len(other_pts) == len(self.pts)
            map((*), self.pts, other_pts) |> sum  # dot product
        case(self, other) = self.pts |> map$(.*other) |*> vector  # scalar multiple
    def __rmul__(self, other) =
        """Necessary to make scalar multiplication commutative."""
        self * other
```

Unlike with addition and subtraction, where we wanted to raise an error if the vector match failed, here, we want to do scalar multiplication if the match fails, so we use a `case def` with a second case for anything that isn't a vector. The first case's body is a block, which first checks that the two vectors have the same length, and then gives the dot product on its last line.

Finally, putting everything together:
```coconut
data vector(*pts):
    """Immutable n-vector."""
    case def __new__:
        """Create a new vector from the given pts."""
        case(cls, v `isinstance` vector) = v  # vector(v) where v is a vector should return v
        case(cls, *pts) = pts |*> makedata$(cls)  # accesses base constructor
    def __abs__(self) =
        """Return the magnitude of the vector."""
        self.pts |> map$(.**2) |> sum |> (.**0.5)
    def __add__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        """Add two vectors together."""
        map((+), self.pts, other_pts) |*> vector
    def __sub__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        """Subtract one vector from another."""
        map((-), self.pts, other_pts) |*> vector
    def __neg__(self) =
        """Retrieve the negative of the vector."""
        self.pts |> map$(-) |*> vector
    case def __mul__:
        """Scalar multiplication and dot product."""
        case(self, vector(*other_pts)) =
            assert len(other_pts) == len(self.pts)
            map((*), self.pts, other_pts) |> sum  # dot product
        case(self, other) = self.pts |> map$(.*other) |*> vector  # scalar multiple
    def __rmul__(self, other) =
        """Necessary to make scalar multiplication commutative."""
        self * other

# Test cases:
vector(1, 2, 3) |> print  # vector(*pts=(1, 2, 3))
vector(4, 5) |> vector |> print  # vector(*pts=(4, 5))
vector(3, 4) |> abs |> print  # 5.0
vector(1, 2) + vector(2, 3) |> print  # vector(*pts=(3, 5))
vector(2, 2) - vector(0, 1) |> print  # vector(*pts=(2, 1))
-vector(1, 3) |> print  # vector(*pts=(-1, -3))
(vector(1, 2) == "string") |> print  # False
(vector(1, 2) == vector(3, 4)) |> print  # False
(vector(2, 4) == vector(2, 4)) |> print  # True
2*vector(1, 2) |> print  # vector(*pts=(2, 4))
vector(1, 2) * vector(1, 3) |> print  # 7
```

Now that was a lot of code. But looking it over, it looks clean, readable, and concise, and it does precisely what we intended it to do: create an algebraic data type for an immutable n-vector that supports the basic vector operations. And we did the whole thing without needing any imperative constructs like state or loops—pure functional programming.

## Case Study 4: `vector_field`

For the next case study, instead of me writing the code, and you looking at it, you'll be writing the code—of course, I won't be looking at it, but I will show you how I would have done it after you give it a shot by yourself.

_The bonus challenge for this section is to write each of the functions we'll be defining in just one line. Try defining them with an `=` to help with that!_

First, let's introduce the general goal of this case study. We want to write a program that will allow us to produce infinite vector fields that we can iterate over and apply operations to. And in our case, we'll say we only care about vectors with components that are integers `>= 0`.

Our first step, therefore, is going to be creating a field of all the points whose `x` and `y` values are integers `>= 0`, which looks something like this:
```
...

(0,2)   ...

(0,1)   (1,1)   ...

(0,0)   (1,0)   (2,0)   ...
```

But since we want to be able to iterate over that plane, we're going to need to linearize it somehow, and the easiest way to do that is to split it up into diagonals, and traverse the first diagonal, then the second diagonal, and so on, like this:
```
(0, 0), (0, 1), (1, 0), (0, 2), (1, 1), (2, 0), ...
```

### `diagonal_line`

Thus, our first function `diagonal_line(n)` should construct an iterator of all the points, represented as coordinate tuples, in the `n`th diagonal, starting with `(0, 0)` as the `0`th diagonal. Like we said at the start of this case study, this is where I let go and you take over. Using all the tools of functional programming that Coconut provides, give `diagonal_line` a shot. When you're done, check your work against my solution below.

Here are some tests that you can use:
```coconut
diagonal_line(0) `isinstance` (list, tuple) |> print  # False (should be an iterator)
diagonal_line(0) |> list |> print  # [(0, 0)]
diagonal_line(1) |> list |> print  # [(0, 1), (1, 0)]
```

_Hint: the `n`th diagonal should contain `n+1` elements, so try starting with `range(n+1)` and then transforming it in some way._

<details>
<summary>Show solution</summary>

That wasn't so bad, now was it? Now, let's take a look at my solution:
```coconut
def diagonal_line(n) = range(n+1) |> map$(i => (i, n-i))
```
Pretty simple, huh? We take `range(n+1)`, and use `map` to transform it into the right sequence of tuples.

</details>

### `linearized_plane`

Now that we've created our diagonal lines, we need to join them together to make the full linearized plane, and to do that we're going to write the function `linearized_plane()`. `linearized_plane` should produce an iterator that goes through all the points in the plane, first all the points in `diagonal_line(0)`, then all the points in `diagonal_line(1)`, and so on. `linearized_plane` is going to be, by necessity, an infinite iterator, since it needs to loop through all the points in the plane, which have no end. To help you accomplish this, remember that the `::` operator is lazy, and won't evaluate its operands until they're needed, which means it can be used to construct infinite iterators.

To test an infinite iterator, we can't turn it into a `list`, since that would never finish. Instead, we'll use **iterator slicing**: putting a `$` before the brackets of an index or a slice makes it work on any iterator, and get no more items from it than it needs to.
```coconut
linearized_plane()$[0] |> print  # (0, 0)
linearized_plane()$[:3] |> list |> print  # [(0, 0), (0, 1), (1, 0)]
```
(You can think of `$` as the _lazy-ify_ operator: `f$(x)` is a lazy version of the call `f(x)`, and `xs$[:3]` is a lazy version of the slice `xs[:3]`.)

_Hint: instead of defining the function as `linearized_plane()`, try defining it as `linearized_plane(n=0)`, where `n` is the diagonal to start at, and use recursion to build up from there._

<details>
<summary>Show solution</summary>

That was a little bit rougher than the first one, but hopefully still not too bad. Let's compare to my solution:
```coconut
def linearized_plane(n=0) = diagonal_line(n) :: linearized_plane(n+1)
```
As you can see, it's a very fundamentally simple solution: just use `::` and recursion to join all the diagonals together in order. In most languages, this would be an infinite loop, but since `::` is lazy, the recursive call only happens once something asks for the points after the first diagonal.

</details>

### `vector_field`

Now that we have a function that builds up all the points we need, it's time to turn them into vectors, and to do that we'll define the new function `vector_field()`, which should turn all the tuples in `linearized_plane` into vectors, using the `vector` type we defined earlier.

Tests (which need the `vector` from the last case study):
```coconut
vector_field()$[0] |> print  # vector(*pts=(0, 0))
vector_field()$[2:3] |> list |> print  # [vector(*pts=(1, 0))]
```

_Hint: Remember, the way we defined `vector`, it takes the components as separate arguments, not a single tuple. You may find the [Coconut built-in `starmap`](./DOCS.md#starmap) useful in dealing with that. `starmap` is to `map` as `|*>` is to `|>`._

<details>
<summary>Show solution</summary>

We're making good progress! Before we move on, check your solution against mine:
```coconut
def vector_field() = linearized_plane() |> starmap$(vector)
```
All we're doing is taking our `linearized_plane` and mapping `vector` over it, but using `starmap` instead of `map` so that `vector` gets called with each element of the tuple as a separate argument.

</details>

### Applications

Now that we've built our vector field, it's time to play around with it. For example, here are the magnitudes of all the vectors in it:
```coconut
magnitude_field = vector_field() |> map$(abs)
magnitude_field$[:3] |> list |> print  # [0.0, 1.0, 1.0]
```
Try doing something cool with vector fields yourself, like
- scaling every vector in the field by some amount, or
- combining two vector fields with `map` and the vector addition we wrote earlier,

then use iterator slicing to take out portions and examine them.

## Case Study 5: `vector` Part II

For some of the applications you might want to use your `vector_field` for, it might be desirable to add some useful methods to our `vector`. In this case study, we're going to be focusing on one in particular: `.angle`.

`.angle` will take one argument, another vector, and compute the angle between the two vectors. Mathematically, that's the arccosine of the dot product of the vectors' respective unit vectors. Thus, before we can implement `.angle`, we're going to need `.unit`. The unit vector of a given vector is that vector divided by its magnitude. Thus, before we can implement `.unit`, and by extension `.angle`, we'll need to start by implementing division.

To test these, add each of them to the end of the `data vector(*pts)` from [Case Study 3](#n-vector-methods), and then run the whole definition again.

### `__truediv__`

Vector division is just scalar division, so we're going to write a `__truediv__` method that takes `self` as the first argument and `other` as the second argument, and returns a new vector the same size as `self` with every element divided by `other`. For an extra challenge, try writing this one in one line using assignment function notation.

Tests:
```coconut
vector(3, 4) / 1 |> print  # vector(*pts=(3.0, 4.0))
vector(2, 4) / 2 |> print  # vector(*pts=(1.0, 2.0))
```

_Hint: Look back at how we implemented scalar multiplication._

<details>
<summary>Show solution</summary>

Here's my solution for you to check against:
```coconut
    def __truediv__(self, other) = self.pts |> map$(./other) |*> vector
```

</details>

### `.unit`

Next up, `.unit`. We're going to write a `unit` method that takes just `self` as its argument and returns a new vector the same size as `self` with each element divided by the magnitude of `self`, which we can retrieve with `abs`. This should be a very simple one-line function.

Tests:
```coconut
vector(0, 1).unit() |> print  # vector(*pts=(0.0, 1.0))
vector(5, 0).unit() |> print  # vector(*pts=(1.0, 0.0))
```

<details>
<summary>Show solution</summary>

Here's my solution:
```coconut
    def unit(self) = self / abs(self)
```

</details>

### `.angle`

This one is going to be a little bit more complicated. As we said, the angle between two vectors is the arccosine (`math.acos`) of the dot product of those vectors' respective unit vectors, and recall that we already implemented the dot product of two vectors when we wrote `__mul__`. So, `.angle` should take `self` as the first argument and `other` as the second argument, and if `other` is a vector, use that formula to compute the angle between `self` and `other`, or if `other` is not a vector, `.angle` should raise a `MatchError`.

Tests:
```coconut
import math
vector(2, 0).angle(vector(3, 0)) |> print  # 0.0
print(vector(1, 0).angle(vector(0, 2)), math.pi/2)  # should be the same
vector(1, 2).angle(5)  # MatchError
```

_Hint: To check that `other` is a `vector`, use a pattern in place of the argument, like we did in the constructor._

<details>
<summary>Show solution</summary>

Here's my solution—take a look:
```coconut
    def angle(self, other `isinstance` vector) = math.acos(self.unit() * other.unit())
```

</details>

And now it's time to put it all together. Feel free to substitute in your own versions of the methods we just defined.

```coconut
import math  # necessary for math.acos in .angle

data vector(*pts):
    """Immutable n-vector."""
    case def __new__:
        """Create a new vector from the given pts."""
        case(cls, v `isinstance` vector) = v  # vector(v) where v is a vector should return v
        case(cls, *pts) = pts |*> makedata$(cls)  # accesses base constructor
    def __abs__(self) =
        """Return the magnitude of the vector."""
        self.pts |> map$(.**2) |> sum |> (.**0.5)
    def __add__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        """Add two vectors together."""
        map((+), self.pts, other_pts) |*> vector
    def __sub__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        """Subtract one vector from another."""
        map((-), self.pts, other_pts) |*> vector
    def __neg__(self) =
        """Retrieve the negative of the vector."""
        self.pts |> map$(-) |*> vector
    case def __mul__:
        """Scalar multiplication and dot product."""
        case(self, vector(*other_pts)) =
            assert len(other_pts) == len(self.pts)
            map((*), self.pts, other_pts) |> sum  # dot product
        case(self, other) = self.pts |> map$(.*other) |*> vector  # scalar multiple
    def __rmul__(self, other) =
        """Necessary to make scalar multiplication commutative."""
        self * other
    # New one-line functions necessary for finding the angle between vectors:
    def __truediv__(self, other) = self.pts |> map$(./other) |*> vector
    def unit(self) = self / abs(self)
    def angle(self, other `isinstance` vector) = math.acos(self.unit() * other.unit())

# Test cases:
vector(3, 4) / 1 |> print  # vector(*pts=(3.0, 4.0))
vector(2, 4) / 2 |> print  # vector(*pts=(1.0, 2.0))
vector(0, 1).unit() |> print  # vector(*pts=(0.0, 1.0))
vector(5, 0).unit() |> print  # vector(*pts=(1.0, 0.0))
vector(2, 0).angle(vector(3, 0)) |> print  # 0.0
print(vector(1, 0).angle(vector(0, 2)), math.pi/2)  # should be the same
vector(1, 2).angle(5)  # MatchError
```

If everything is working, you can try going back to playing around with `vector_field` [applications](#applications) using our new methods.

## Case Study 6: Binary Trees with `union`

For our last case study, we're going to build a binary tree, and in doing so, introduce a kind of type that's at the heart of functional programming: a _sum type_, a type whose values must be exactly one of a fixed set of alternatives. A binary tree is a perfect example: every tree is either empty, a leaf holding a value, or a node with a left subtree and a right subtree, and nothing else.

### Defining a Sum Type

In Coconut, sum types are defined with `union`, where each `data` line inside of the `union` defines one of the alternatives, called _variants_, as its own `data` type:
```coconut
union Tree:
    """A binary tree."""
    data Empty()
    data Leaf(n)
    data Node(l, r)

# Test cases:
Node(Empty(), Leaf(10)) |> print  # Node(l=Empty(), r=Leaf(n=10))
Leaf(10) `isinstance` Tree |> print  # True
```
Each variant is an ordinary `data` type, just like our `vector` from earlier, so we can construct them, print them, and pattern-match on them. And every variant is a `Tree`, so `` Leaf(10) `isinstance` Tree `` is `True`. Notice that we wrote `Leaf(10)`, not `Tree.Leaf(10)`: the variants are defined right next to `Tree`, just as if their `data` statements had been written outside of it.

Now let's write a function to compute the size of a tree, meaning the number of leaves in it. Since a `Tree` has exactly three variants, the most natural way to write `size` is with one case for each:
```coconut
case def size:
    """Count the leaves in a tree."""
    case(Empty()) = 0
    case(Leaf(_)) = 1
    case(Node(l, r)) = size(l) + size(r)

# Test cases:
Empty() |> size |> print  # 0
Node(Empty(), Leaf(10)) |> size |> print  # 1
Node(Leaf(1), Node(Leaf(2), Leaf(3))) |> size |> print  # 3
```
Notice how the patterns mirror the definition of `Tree` exactly: to take apart a `Node(l, r)`, we just write the pattern `Node(l, r)`. (The `_` in `Leaf(_)` matches anything, without giving it a name, since we don't need the value here.)

**Your turn:** write a function `leaves` that returns an iterator of all the values in a tree's leaves, from left to right. Try to make it lazy, using the `::` operator we saw in the `quick_sort` case study.
```coconut
# Test cases:
Empty() |> leaves |> list |> print  # []
Node(Leaf(1), Node(Leaf(2), Leaf(3))) |> leaves |> list |> print  # [1, 2, 3]
```

<details>
<summary>Show solution</summary>

```coconut
case def leaves:
    """Iterate over the values in a tree's leaves."""
    case(Empty()) = ()
    case(Leaf(n)) = (n,)
    case(Node(l, r)) = leaves(l) :: leaves(r)
```
An empty tree has no leaves, a leaf has just one, and a node's leaves are its left subtree's leaves followed by its right subtree's, chained together lazily with `::`.

</details>

So far in this case study, we've pattern-matched on a function's arguments, which is what `case def` is for. But sometimes you'll want to pattern-match on some other value, like one you've computed. For that, there's the `match` _expression_, which looks like a `match` block, except that each `case` gives a value after an `=`, just like the cases of a `case def` do. The whole `match` evaluates to the value of the first `case` that matches (raising a `MatchError` if none do, unless there's a `case _ =` at the end to fall back on). A `match` expression can go on the right-hand side of an assignment, after `return`, or, as here, after the `=` of a function, where it matches on the list of a tree's leaves:
```coconut
def describe(t) = match t |> leaves |> list:
    case [] = "a tree with no leaves"
    case [n] = f"a tree with one leaf, holding {n}"
    case [first] + _ = f"a tree with {size(t)} leaves, starting with {first}"

# Test cases:
Empty() |> describe |> print  # a tree with no leaves
Leaf(10) |> describe |> print  # a tree with one leaf, holding 10
Node(Leaf(1), Node(Leaf(2), Leaf(3))) |> describe |> print  # a tree with 3 leaves, starting with 1
```

### Sharing Methods with `with:`

Since every variant is a `Tree`, a method that every tree should have can go in `Tree` itself. That's what a `with:` block at the end of a `union` is for: it's the body of the class `Tree`, which every variant inherits from. For example, here's `Tree` again, this time with a `mirror` method that flips a tree from left to right:
```coconut
union Tree:
    """A binary tree."""
    data Empty()
    data Leaf(n)
    data Node(l, r)
    with:
        case def mirror:
            case(Node(l, r)) = Node(r.mirror(), l.mirror())
            case(self) = self

# Test cases:
Node(Leaf(1), Node(Leaf(2), Leaf(3))).mirror() |> print  # Node(l=Node(l=Leaf(n=3), r=Leaf(n=2)), r=Leaf(n=1))
Leaf(10).mirror() |> print  # Leaf(n=10)
```
Since `self` is always one of the variants, `mirror`'s cases can pattern-match on it just like `size` does: a `Node` is mirrored by swapping (and mirroring) its subtrees, and any other tree is its own mirror image. (A variant can still define its own version of a method in its own body, as in `data Node(l, r):` followed by an indented `def mirror(self) = ...`, which then takes precedence over the one in `with:`.)

### Exhaustiveness Checking

The big advantage of a sum type is that it lets the computer check your work: since a `Tree` can only ever be one of three things, a function on `Tree`s that forgets one of them is a bug, and one that can be caught before the code ever runs.

Coconut lets your type checker do exactly that. To see it in action, put the following in a file `tree.coco`. This version of `Tree` adds type annotations to its fields, and gives `depth` a type signature with `type(...)` (which tells type checkers what `depth` accepts and returns), but `depth` is missing its `Node` case:
```coconut
union Tree:
    """A binary tree."""
    data Empty()
    data Leaf(n: int)
    data Node(l: Tree, r: Tree)

case def depth:
    """Compute the depth of a tree."""
    type(t: Tree) -> int
    case(Empty()) = 0
    case(Leaf(_)) = 1
```
Then compile it with Coconut's [Pyright integration](./DOCS.md#pyright-integration) (which requires installing Pyright, e.g. with `pip install "coconut[pyright]"`):
```
coconut tree.coco --pyright
```
and Pyright will tell you exactly what's missing:
```
tree.coco:7: error: not every union variant is handled (unhandled: Node) [reportArgumentType]
    case def depth:
```
Add the missing case,
```coconut
    case(Node(l, r)) = 1 + max(depth(l), depth(r))
```
and the error goes away.

The same check applies to every `case def` whose `type(...)` signature takes a `union`, and to every `match` on one (including `match` expressions), so if you later add a fourth variant to `Tree`, your type checker will point out every function that needs to handle it. For more on what Coconut checks and when, see the documentation on [exhaustiveness checking](./DOCS.md#exhaustiveness-checking), and for more on what can go in a `union`, see the documentation on [`union`](./DOCS.md#union).

## Filling in the Gaps

And with that, this tutorial is out of case studies—but that doesn't mean Coconut is out of features! In this last section, we'll touch on some of the other useful features of Coconut that we managed to miss in the case studies.

### Implicit Partials

You've already seen `(.*2)` as a short way to write `x => x * 2`, and `.bit_length()` as a function that calls a method. There are more of these [implicit partials](./DOCS.md#implicit-partial-application), which are all expressions with something missing that evaluate to a function that takes it. They're especially useful in pipelines:
```coconut
"hello, world" |> .split(", ") |> print  # ['hello', 'world']
[(1, "x"), (2, "y")] |> map$(.[1]) |> list |> print  # ['x', 'y']
vector2(3, 4) |> .x |> print  # 3
range(10) |> .$[2:5] |> list |> print  # [2, 3, 4]
```

One thing to look out for is that only one operator can be used like that. To check whether numbers are even, `(.%2==0)` doesn't work, since it means `x => x % (2==0)`, and Coconut will warn you about it. Use `x => x % 2 == 0` instead.

### None-Aware Operators

In Python, `None` is used everywhere to mean "nothing here," which leads to a lot of `x if x is not None else ...` checks. Coconut provides [`None`-aware operators](./DOCS.md#none-coalescing) to write those for you. The `??` operator evaluates to its left side unless that's `None`, in which case it evaluates to its right side (which it only evaluates if it needs to). Unlike `or`, it doesn't replace other falsy values like `0` or `""`:
```coconut
(None ?? "default") |> print  # default
(0 ?? "default") |> print  # 0
```

Adding a `?` before attribute access, indexing, or a function call short-circuits the rest of the expression if what came before it is `None`, and the `|?>` pipe only calls the function if the value being piped into it isn't `None`:
```coconut
import re

re.match(r"\d+", "42 apples")?.group() |> print  # 42
re.match(r"\d+", "no apples")?.group() |> print  # None
({"a": [1, 2]}.get("b")?[0] ?? 0) |> print  # 0
"42" |?> int |> print  # 42
None |?> int |> print  # None
```

There's also an in-place version of `??`, which only assigns to a variable if it's currently `None`:
```coconut
timeout = None
timeout ??= 30
timeout |> print  # 30
```

### Lazy Lists

If you put a list in "banana brackets", `(|` and `|)`, instead of normal brackets, you get a lazy list, whose items are only evaluated once they're needed:
```coconut
xs = (| 1, 2, 1/0 |)
xs$[:2] |> list |> print  # [1, 2]
```
The `1/0` never gets evaluated, so there's no error. Unlike a Python iterator, a lazy list can be iterated over multiple times.

### Infinite Iterators

Laziness is what lets Coconut work with infinite iterators just like finite ones, as we saw in the `vector_field` case study. For example, here's an infinite iterator of all the integers starting from `n`, built up with `::`, which only ever computes as much of itself as you ask for:
```coconut
def count_from(n) = (n,) :: count_from(n + 1)

count_from(5)$[:5] |> list |> print  # [5, 6, 7, 8, 9]
```

**Your turn:** define `fib()`, an infinite iterator of the [Fibonacci numbers](https://en.wikipedia.org/wiki/Fibonacci_sequence) `0, 1, 1, 2, 3, 5, 8, ...`, where each number is the sum of the two before it. _Hint: the Fibonacci numbers after the first two are what you get by adding together the Fibonacci numbers and the Fibonacci numbers shifted over by one, so try using `map((+), ...)`._
```coconut
# Test cases:
fib()$[:10] |> list |> print  # [0, 1, 1, 2, 3, 5, 8, 13, 21, 34]
fib()$[20] |> print  # 6765
```

<details>
<summary>Show solution</summary>

```coconut
@recursive_generator
def fib() = (0, 1) :: map((+), fib(), fib()$[1:])
```
The first two Fibonacci numbers are `0` and `1`, and after that, each one is the sum of the corresponding elements of `fib()` and `fib()$[1:]`. Note the [`recursive_generator`](./DOCS.md#recursive_generator) decorator: without it, every call to `fib()` would compute the whole sequence over again from scratch, but with it, all the calls share the same lazily-computed results, so `fib()` only ever computes each Fibonacci number once.

</details>

### Built-Ins for Iterators

Coconut comes with a whole toolkit of built-in functions for working with iterators, so before you write a loop (or a helper function of your own), it's worth checking whether there's a built-in that already does what you want. Here are a few of the most useful:
```coconut
range(1, 6) |> scan$((+)) |> list |> print  # [1, 3, 6, 10, 15]
range(1, 6) |> windowsof$(2) |> list |> print  # [(1, 2), (2, 3), (3, 4), (4, 5)]
range(1, 6) |> groupsof$(2) |> list |> print  # [(1, 2), (3, 4), (5,)]
[[1, 2], [3], [4, 5]] |> flatten |> list |> print  # [1, 2, 3, 4, 5]
cartesian_product("ab", [1, 2]) |> list |> print  # [('a', 1), ('a', 2), ('b', 1), ('b', 2)]
```
`scan` is like `reduce`, except that it gives you every intermediate result (here, running totals) rather than just the last one. `windowsof(size, ...)` slides a window of the given size along its input, while `groupsof(size, ...)` splits it into chunks of that size. `flatten` removes one level of nesting, and `cartesian_product` gives you every combination of its inputs' elements, replacing nested `for` loops.

`scan`, `windowsof`, `groupsof`, and `flatten` even work on infinite iterators. For example, here are all the running totals of `1, 2, 3, ...` that are less than 20, using the infinite iterator `count(1)` and `takewhile`:
```coconut
count(1) |> scan$((+)) |> takewhile$(.<20) |> list |> print  # [1, 3, 6, 10, 15]
```

For the full list, including `takewhile`, `dropwhile`, `count`, `cycle`, and `zip_longest`, see the documentation on [built-ins for working with iterators](./DOCS.md#built-ins-for-working-with-iterators).

**Your turn:** use `windowsof` to write a function `is_sorted` that checks whether its input is in ascending order. _Hint: `starmap` calls a function with each tuple's elements as separate arguments, and `all` checks that everything in an iterable is true._
```coconut
# Test cases:
[1, 2, 2, 5] |> is_sorted |> print  # True
[3, 1, 2] |> is_sorted |> print  # False
[] |> is_sorted |> print  # True
```

<details>
<summary>Show solution</summary>

```coconut
def is_sorted(xs) = xs |> windowsof$(2) |> starmap$(<=) |> all
```
Each window `(a, b)` is a pair of neighboring elements, `starmap$(<=)` checks that `a <= b` for each pair, and `all` makes sure that every check passed.

</details>

### Function Composition

If you find yourself writing a function that just puts its argument through a pipeline, you can build it out of other functions with `..>` instead. `f ..> g` is a new function that calls `f` with its arguments and then `g` with the result:
```coconut
first_word = .split() ..> .[0] ..> .lower()
first_word("Hello there, world") |> print  # hello

add = (+)
square = x => x ** 2
(add ..> square)(3, 1) |> print  # 16
```
As with pipes, there's also `..*>`, which passes what the first function returns to the second as separate arguments.

### Point-Free Helpers

Together with function composition and partial application, a handful of built-in higher-order functions make it possible to define many functions without ever naming their arguments, a style known as _point-free_ programming. The most powerful of these is [`lift`](./DOCS.md#lift-and-lift_apart), which "lifts" a function so that it takes functions as its arguments, such that `lift(f)(g, h)(x)` is `f(g(x), h(x))`:
```coconut
mean = lift(/)(sum, len)

mean([1, 2, 3, 6]) |> print  # 3.0
```
Here `mean(xs)` is `sum(xs) / len(xs)`, but we never had to mention `xs`.

**Your turn:** use `lift` to define `spread`, which computes the difference between the largest and smallest numbers in a list, without naming its argument.
```coconut
# Test cases:
[3, 1, 4, 1, 5] |> spread |> print  # 4
[7] |> spread |> print  # 0
```

<details>
<summary>Show solution</summary>

```coconut
spread = lift(-)(max, min)
```
`lift(-)(max, min)(xs)` is `max(xs) - min(xs)`.

</details>

Then there's [`ident`](./DOCS.md#ident), the identity function, which takes an optional `side_effect` function to call on its argument before returning it. That makes `ident$(side_effect=print)` a great tool for debugging pipelines, since you can drop it in anywhere to see what's flowing through without changing the result:
```coconut
total = range(3) |> map$(.*10) |> map$(ident$(side_effect=print)) |> sum  # prints 0, 10, and 20
total |> print  # 30
```

Finally, `const(x)` makes a function that always returns `x`, and `flip(f)` reverses the order of `f`'s arguments:
```coconut
[1, 2, 3] |> map$(const(0)) |> list |> print  # [0, 0, 0]
flip(pow)(2, 3) |> print  # 9
```

### Type Annotations

You can use Python's type annotations in Coconut, and check them with a static type checker like [Pyright](https://github.com/microsoft/pyright) or [MyPy](https://mypy-lang.org/), by compiling your code with [`--pyright`](./DOCS.md#pyright-integration) or [`--mypy`](./DOCS.md#mypy-integration), like we did for [exhaustiveness checking](#exhaustiveness-checking). Any errors point to your Coconut code. For example, if `lengths.coco` has
```coconut
def plus1(x: int) -> int = x + 1

"abc" |> plus1 |> print  # TypeError
```
then `coconut lengths.coco --pyright` shows
```
lengths.coco:3: error: Argument of type "Literal['abc']" cannot be assigned to parameter "x" of type "int" in function "plus1"
  "Literal['abc']" is not assignable to "int" [reportArgumentType]
    "abc" |> plus1 |> print  # TypeError
```

Coconut also has its own [enhanced type annotation syntax](./DOCS.md#enhanced-type-annotation) for writing complex types without having to import anything from `typing`, like so:
```coconut
def int_map(
    f: int -> int,
    xs: int$[],
) -> int[] =
    xs |> map$(f) |> list

int_map((.+1), range(3)) |> print  # [1, 2, 3]
```
Here, `int -> int` is a function from an `int` to an `int`, `int$[]` is any iterable of `int`s, and `int[]` is a sequence of `int`s, such as a list. There's also `(int; str)` for a tuple of an `int` and a `str`, and `int?` for an `int` or `None`.

### Checking Your Code

Besides type checking, Coconut can check your code for a lot more than just syntax errors:
- **`--strict`** enables a set of [style checks](./DOCS.md#strict-mode) and turns all of Coconut's warnings into errors. We recommend always using `--strict` for new code.
- **`--pure`** additionally enforces [functional programming norms](./DOCS.md#pure-mode), such as not reassigning variables or mutating objects. It's optional, but if you want to write purely functional code, `--pure` will keep you honest.
- **`--format`** doesn't check your code but rather [formats](./DOCS.md#formatting) it, in place, as in `coconut --format hello_world.coco`.

To turn on `--strict` or `--pure` for a whole project, put this in your `pyproject.toml`:
```toml
[tool.coconut]
strict = true
```

### Further Reading

And that's it for this tutorial! But that's hardly it for Coconut. All of the features examined in this tutorial, as well as a bunch of others, are detailed in Coconut's [documentation](./DOCS.md). A few more that are worth knowing about: [anonymous namedtuples](./DOCS.md#anonymous-namedtuples) like `(x=1, y=2)`, [keyword argument name elision](./DOCS.md#keyword-argument-name-elision) (`f(x=)` for `f(x=x)`), [statement lambdas](./DOCS.md#statement-lambdas), pattern-matching [`for` loops](./DOCS.md#match-for) and [comprehensions](./DOCS.md#match-comprehensions), [`Expected`](./DOCS.md#expected) for handling errors without exceptions, [`process_map` and `thread_map`](./DOCS.md#process_map-and-thread_map) for running a `map` in parallel, [multidimensional array literals](./DOCS.md#multidimensional-array-literalconcatenation-syntax) like `[1, 2;; 3, 4]`, and [custom operators](./DOCS.md#custom-operators).

If you're having an AI assistant write Coconut for you, point it at Coconut's [guide for AI assistants](https://coconut.readthedocs.io/en/master/llms.txt) (also available by running `coconut --ai-docs`), which covers idiomatic Coconut style and common pitfalls.

Also, if you have any other questions not covered in this tutorial, feel free to [raise an issue on GitHub](https://github.com/evhub/coconut/issues/new)!

Finally, if you'd like to get involved in the development of Coconut, all the code is available completely open-source on Coconut's [GitHub](https://github.com/evhub/coconut). Contributing is as simple as forking the code, making your changes, and proposing a pull request! See Coconut's [contributing guidelines](./CONTRIBUTING.md) for more information.
