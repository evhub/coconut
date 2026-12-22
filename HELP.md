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

Why use Coconut? Coconut is built to be useful. Coconut enhances the repertoire of Python programmers to include the tools of modern functional programming, in such a way that those tools are _easy_ to use and immensely _powerful;_ that is, Coconut does to functional programming what Python did to imperative programming.

Specifically, Coconut adds to Python _built-in, syntactical support_ for:
- pipeline-style programming
- pattern-matching, including multi-case pattern-matching functions
- algebraic data types, including sum types whose exhaustiveness your type checker can check
- destructuring assignment
- partial application
- lazy lists and lazy iterator chaining and slicing
- function composition
- prettier lambdas
- infix notation
- operator functions
- None-aware operators
- tail call optimization
- where statements

and much more!

### How to Use This Tutorial

This tutorial is a series of case studies, each of which shows how to use Coconut to solve a particular problem. The best way to follow along is to try out each example yourself, either by copying and pasting it into the Coconut interpreter (which we'll set up in a moment) or by putting it in a `.coco` file and running it.

Along the way, you'll see sections marked **Your turn**. Those are exercises for you to try on your own before looking at the solution, which you can show by clicking on it.

_Want to run the examples without installing anything? Try the <a href="https://coconut.readthedocs.io/en/master/interactive.html">interactive version of this tutorial</a>, where you can edit and run every example right in your browser._

_Some of this tutorial's exercises were adapted from the interactive Coconut tutorial written by Thomas Dickstein, Nma Mbeledogu, Maya Minier, Anthony Seto, and Parnika Sharma._

### Installation

At its very core, Coconut is a compiler that turns Coconut code into Python code. That means that anywhere where you can use a Python script, you can also use a compiled Coconut script. To access that core compiler, Coconut comes with a command-line utility, which can
- compile single Coconut files or entire Coconut projects,
- interpret Coconut code on-the-fly, and
- hook into existing Python applications like IPython/Jupyter and MyPy.

Installing Coconut, including all the features above, is drop-dead simple. Just

1. install [Python](https://www.python.org/downloads/),
2. open a command-line prompt,
3. and enter:
```
pip install coconut
```

_Note: If you are having trouble installing Coconut, try following the debugging steps in the [installation section of Coconut's documentation](./DOCS.md#installation)._

To check that your installation is functioning properly, try entering into the command line
```
coconut -h
```
which should display Coconut's command-line help.

_Note: If you're having trouble, or if anything mentioned in this tutorial doesn't seem to work for you, feel free to [raise an issue on GitHub](https://github.com/evhub/coconut/issues/new)!_

## Starting Out

### Using the Interpreter

Now that you've got Coconut installed, the obvious first thing to do is to play around with it. To launch the Coconut interpreter, just go to the command line and type
```
coconut
```
and you should see something like
```coconut
Coconut Interpreter vX.X.X (Python X.X):
(enter 'exit()' or press Ctrl-D to end)
>>>
```
which is Coconut's way of telling you you're ready to start entering code for it to evaluate. So let's do that!

In case you missed it earlier, _all valid Python 3 is valid Coconut_. That doesn't mean compiled Coconut will only run on Python 3—in fact, compiled Coconut will run the same on any Python version—but it does mean that only Python 3 code is guaranteed to compile as Coconut code.

That means that if you're familiar with Python, you're already familiar with a good deal of Coconut's core syntax and Coconut's entire standard library. To show that, let's try entering some basic Python into the Coconut interpreter. For example:
```coconut_pycon
>>> "hello, world!"
'hello, world!'
>>> 1 + 1
2
```

But Coconut is much more than just Python. For a first taste, here's one of Coconut's most commonly-used features: the pipe operator `|>`, which passes the value on its left into the function on its right. So `x |> f` is just `f(x)`, but it lets you write a series of function calls in the order that they actually happen, rather than inside-out. For example, here's some Python that adds up the even numbers below 10:
```coconut_python
print(sum(filter(lambda x: x % 2 == 0, range(10))))
```
and here's the same thing as a Coconut pipeline:
```coconut
range(10) |> filter$(x => x % 2 == 0) |> sum |> print  # 20
```
Read left to right: take `range(10)`, filter it down to the even numbers, sum those, and print the result. We'll see exactly what `filter$(...)` (partial application) and `x => ...` (Coconut's lambda syntax) mean later on, but you can probably already guess.

**Your turn:** write a pipeline that prints the squares of the numbers from 1 to 5 as a list, i.e. `[1, 4, 9, 16, 25]`. _Hint: start with `range(1, 6)` and use `map`._

<details>
<summary>Show solution</summary>

```coconut
range(1, 6) |> map$(x => x**2) |> list |> print  # [1, 4, 9, 16, 25]
```

</details>

### Writing Coconut Files

Of course, while being able to interpret Coconut code on-the-fly is a great thing, it wouldn't be very useful without the ability to write and compile larger programs. To that end, it's time to write our first Coconut program: "hello, world!" Coconut-style.

First, we're going to need to create a file to put our code into. The file extension for Coconut source files is `.coco`, so let's create the new file `hello_world.coco`. After you do that, you should take the time now to set up your text editor to properly highlight Coconut code. For instructions on how to do that, see the documentation on [Coconut syntax highlighting](./DOCS.md#syntax-highlighting).

Now let's put some code in our `hello_world.coco` file. Unlike in Python, where headers like
```coconut_python
#!/usr/bin/env python
# -*- coding: UTF-8 -*-
from __future__ import print_function, absolute_import, unicode_literals, division
```
are common and often very necessary, the Coconut compiler will automatically take care of all of that for you, so all you need to worry about is your own code. To that end, let's add the code for our "hello, world!" program.

In pure Python 3, "hello, world!" is
```coconut_python
print("hello, world!")
```
and while that will work in Coconut, equally as valid is to use a pipeline-style approach, which is what we'll do, and write
```coconut
"hello, world!" |> print
```
which should let you see very clearly how Coconut's `|>` operator enables pipeline-style programming: it allows an object to be passed along from function to function, with a different operation performed at each step. In this case, we are piping the object `"hello, world!"` into the operation `print`. Now let's save our simple "hello, world!" program, and try to run it.

### Using the Compiler

Compiling Coconut files and projects with the Coconut command-line utility is incredibly simple. Just `cd` into the directory of your `hello_world.coco` file and type
```
coconut hello_world.coco
```
which should give the output
```
Compiling         hello_world.coco ...
Compiled to       hello_world.py .
```
and deposit a new `hello_world.py` file in the same directory as the `hello_world.coco` file. You should then be able to run that file with
```
python hello_world.py
```
which should produce `hello, world!` as the output.

_Note: You can compile and run your code all in one step if you use Coconut's `--run` option (`-r` for short)._

Compiling single files is not the only way to use the Coconut command-line utility, however. We can also compile all the Coconut files in a given directory simply by passing that directory as the first argument, which will get rid of the need to run the same Coconut header code in each file by storing it in a `__coconut__.py` file in the same directory.

The Coconut compiler supports a large variety of different compilation options, the help for which can always be accessed by entering `coconut -h` into the command line. One of the most useful of these is `--line-numbers` (or `-l` for short). Using `--line-numbers` will add the line numbers of your source code as comments in the compiled code, allowing you to see what line in your source code corresponds to a line in the compiled code where an error occurred, for ease of debugging.

_Note: When writing new Coconut code, we recommend compiling with `--strict`, which turns warnings into errors and enables extra style checks to keep your code clean. See [Checking Your Code](#checking-your-code) for more ways to have Coconut check your code._

_Note: If you don't need the full control of the Coconut compiler, you can also [access your Coconut code just by importing it](./DOCS.md#automatic-compilation), either from the Coconut interpreter, or in any Python file where you import [`coconut.api`](./DOCS.md#coconut-api)._

### Using IPython/Jupyter

Although all different types of programming can benefit from using more functional techniques, scientific computing, perhaps more than any other field, lends itself very well to functional programming, an observation the case studies in this tutorial are very good examples of. That's why Coconut aims to provide extensive support for the established tools of scientific computing in Python.

To that end, Coconut provides [built-in IPython/Jupyter support](./DOCS.md#ipythonjupyter-support). To launch a Jupyter notebook with Coconut, just enter the command
```
coconut --jupyter notebook
```

_Alternatively, to launch the Jupyter interpreter with Coconut as the kernel, run `coconut --jupyter console` instead. Additionally, you can launch an interactive Coconut Jupyter console initialized from the current namespace by inserting `from coconut import embed; embed()` into your code, which can be a very useful debugging tool._

### Case Studies

Because Coconut is built to be useful, the best way to demo it is to show it in action. To that end, the majority of this tutorial will be showing how to apply Coconut to solve particular problems, which we'll call case studies.

These case studies are not intended to provide a complete picture of all of Coconut's features. For that, see Coconut's [documentation](./DOCS.md). Instead, they are intended to show how Coconut can actually be used to solve practical programming problems.

## Case Study 1: `factorial`

In the first case study we will be defining a `factorial` function, that is, a function that computes `n!` where `n` is an integer `>= 0`. This is somewhat of a toy example, since Python can fairly easily do this, but it will serve as a good showcase of some of the basic features of Coconut and how they can be used to great effect.

To start off with, we're going to have to decide what sort of an implementation of `factorial` we want. There are many different ways to tackle this problem, but for the sake of concision we'll split them into four major categories: imperative, recursive, iterative, and `case def`.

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
-1 |> factorial |> print  # TypeError
0.5 |> factorial |> print  # TypeError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```

Before we delve into what exactly is happening here, let's give it a run and make sure the test cases check out. If we were really writing a Coconut program, we'd want to save and compile an actual file, but since we're just playing around, let's try copy-pasting into the interpreter. Here, you should get two `TypeErrors`, then `1`, then `6`.

Now that we've verified it works, let's take a look at what's going on. Since the imperative approach is a fundamentally non-functional method, Coconut can't help us improve this example very much. Even here, though, the use of Coconut's infix notation (where the function is put in-between its arguments, surrounded in backticks) in `` n `isinstance` int `` makes the code slightly cleaner and easier to read.

### Recursive Method

The recursive approach is the first of the fundamentally functional approaches, in that it doesn't involve the state change and loops of the imperative approach. Recursive approaches avoid the need to change variables by making that variable change implicit in the recursive function call. Here's the recursive approach to the `factorial` problem in Coconut:
```coconut
def factorial(n):
    """Compute n! where n is an integer >= 0."""
    match n:
        case 0:
            return 1
        case x `isinstance` int if x > 0:
            return x * factorial(x-1)
    else:
        raise TypeError("the argument to factorial must be an integer >= 0")

# Test cases:
-1 |> factorial |> print  # TypeError
0.5 |> factorial |> print  # TypeError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```

Go ahead and copy and paste the code and tests into the interpreter. You should get the same test results as you got for the imperative version—but you can probably tell there's quite a lot more going on here than there. That's intentional: Coconut is intended for functional programming, not imperative programming, and so its new features are built to be most useful when programming in a functional style.

Let's take a look at the specifics of the syntax in this example. The first thing we see is `match n`. This statement starts a `case` block, in which only `case` statements can occur. Each `case` statement will attempt to match its given pattern against the value in the `case` block. Only the first successful match inside of any given `case` block will be executed. When a match is successful, any variable bindings in that match will also be performed. Additionally, as is true in this case, `case` statements can also have `if` guards that will check the given condition before the match is considered final. Finally, after the `case` block, an `else` statement is allowed, which will only be executed if no `case` statement is.

Specifically, in this example, the first `case` statement checks whether `n` matches to `0`. If it does, it executes `return 1`. Then the second `case` statement checks whether `n` matches to `` x `isinstance` int ``, which checks that `n` is an `int` (using `isinstance`) and assigns `x = n` if so, then checks whether `x > 0`, and if so, executes `return x * factorial(x-1)`. If neither of those two statements are executed, the `else` statement triggers and executes `raise TypeError("the argument to factorial must be an integer >= 0")`.

Although this example is very basic, pattern-matching is both one of Coconut's most powerful and most complicated features. As a general intuitive guide, it is helpful to think _assignment_ whenever you see the keyword `match`. A good way to showcase this is that all `match` statements can be converted into equivalent destructuring assignment statements, which are also valid Coconut. In this case, the destructuring assignment equivalent to the `factorial` function above would be:
```coconut
def factorial(n):
    """Compute n! where n is an integer >= 0."""
    try:
        # The only value that can be assigned to 0 is 0, since 0 is an
        # immutable constant; thus, this assignment fails if n is not 0.
        0 = n
    except MatchError:
        pass
    else:
        return 1
    try:
        # This attempts to assign n to x, which has been declared to be
        # an int; since only an int can be assigned to an int, this
        # fails if n is not an int.
        x `isinstance` int = n
    except MatchError:
        pass
    else:
        if x > 0:
            return x * factorial(x-1)
    raise TypeError("the argument to factorial must be an integer >= 0")

# Test cases:
-1 |> factorial |> print  # TypeError
0.5 |> factorial |> print  # TypeError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```

First, copy and paste! While this destructuring assignment equivalent should work, it is much more cumbersome than `match` statements when you expect that they'll fail, which is why `match` statement syntax exists. But the destructuring assignment equivalent illuminates what exactly the pattern-matching is doing, by making it clear that `match` statements are really just fancy destructuring assignment statements. In fact, to be explicit about using destructuring assignment instead of normal assignment, the `match` keyword can be put before a destructuring assignment statement to signify it as such.

It will be helpful to, as we continue to use Coconut's pattern-matching and destructuring assignment statements in further examples, think _assignment_ whenever you see the keyword `match`.

Next, we can make a couple of simple improvements to our `factorial` function. First, we don't actually need to assign `x` as a new variable, since it has the same value as `n`, so if we use `_` instead of `x`, Coconut won't ever actually assign the variable. Thus, we can rewrite our `factorial` function as:
```coconut
def factorial(n):
    """Compute n! where n is an integer >= 0."""
    match n:
        case 0:
            return 1
        case _ `isinstance` int if n > 0:
            return n * factorial(n-1)
    else:
        raise TypeError("the argument to factorial must be an integer >= 0")

# Test cases:
-1 |> factorial |> print  # TypeError
0.5 |> factorial |> print  # TypeError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```

Copy, paste! This new `factorial` function should behave exactly the same as before.

Second, we can replace the `` _ `isinstance` int `` pattern with the class pattern `int()`, which, when used with no arguments like that, is equivalent. Thus, we can again rewrite our `factorial` function to:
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
-1 |> factorial |> print  # TypeError
0.5 |> factorial |> print  # TypeError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```

Up until now, for the recursive method, we have only dealt with pattern-matching, but there's actually another way that Coconut allows us to improve our `factorial` function. Coconut performs automatic tail call optimization, which means that whenever a function directly returns a call to another function, Coconut will optimize away the additional call. Thus, we can improve our `factorial` function by rewriting it to use a tail call:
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
-1 |> factorial |> print  # TypeError
0.5 |> factorial |> print  # TypeError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```

Copy, paste! This new `factorial` function is equivalent to the original version, with the exception that it will never raise a `RuntimeError` due to reaching Python's maximum recursion depth, since Coconut will optimize away the tail call.

Notice that we also defined this version with `recursive def` instead of just `def`. That tells Coconut that `factorial` is meant to run as a loop, so Coconut checks that it really does: if any of the calls that `factorial` makes to itself can't be turned into a loop, like the `return n * factorial(n-1)` from before (which still has to do the multiplication after the call returns), it's a compile error rather than a function that might run out of stack.

### Iterative Method

The other main functional approach is the iterative one. Iterative approaches avoid the need for state change and loops by using higher-order functions, those that take other functions as their arguments, like `map` and `reduce`, to abstract out the basic operations being performed. In Coconut, the iterative approach to the `factorial` problem is:
```coconut
def factorial(n):
    """Compute n! where n is an integer >= 0."""
    match n:
        case 0:
            return 1
        case int() if n > 0:
            return range(1, n+1) |> reduce$(*)
    else:
        raise TypeError("the argument to factorial must be an integer >= 0")

# Test cases:
-1 |> factorial |> print  # TypeError
0.5 |> factorial |> print  # TypeError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```

Copy, paste! This definition differs from the recursive definition only by one line. That's intentional: because both the iterative and recursive approaches are functional approaches, Coconut can provide a great assist in making the code cleaner and more readable. The one line that differs is this one:
```coconut
return range(1, n+1) |> reduce$(*)
```

Let's break down what's happening on this line. First, the `range` function constructs an iterator of all the numbers that need to be multiplied together. Then, it is piped into the function `reduce$(*)`, which does that multiplication. But how? What is `reduce$(*)`?

We'll start with the base, the `reduce` function. `reduce` used to exist as a built-in in Python 2, and Coconut brings it back. `reduce` is a higher-order function that takes a function of two arguments as its first argument, and an iterator as its second argument, and applies that function to the given iterator by starting with the first element, and calling the function on the accumulated call so far and the next element, until the iterator is exhausted. Here's a visual representation:
```coconut
reduce(f, (a, b, c, d))

acc                 iter
                    (a, b, c, d)
a                   (b, c, d)
f(a, b)             (c, d)
f(f(a, b), c)       (d)
f(f(f(a, b), c), d)

return acc
```

Now let's take a look at what we do to `reduce` to make it multiply all the numbers we feed into it together. The Coconut code that we saw for that was `reduce$(*)`. There are two different Coconut constructs being used here: the operator function for multiplication in the form of `(*)`, and partial application in the form of `$`.

First, the operator function. In Coconut, a function form of any operator can be retrieved by surrounding that operator in parentheses. In this case, `(*)` is roughly equivalent to `lambda x, y: x*y`, but much cleaner and neater. In Coconut's lambda syntax, `(*)` is also equivalent to `(x, y) => x*y`, which we will use from now on for all lambdas, even though both are legal Coconut, because Python's `lambda` statement is too ugly and bulky to use regularly.

_Note: If Coconut's `--strict` mode is enabled, which will force your code to obey certain cleanliness standards, it will raise an error whenever Python `lambda` statements are used._

Second, the partial application. Think of partial application as _lazy function calling_, and `$` as the _lazy-ify_ operator, where lazy just means "don't evaluate this until you need to." In Coconut, if a function call is prefixed by a `$`, like in this example, instead of actually performing the function call, a new function is returned with the given arguments already provided to it, so that when it is then called, it will be called with both the partially-applied arguments and the new arguments, in that order. In this case, `reduce$(*)` is roughly equivalent to `(*args, **kwargs) => reduce((*), *args, **kwargs)`.

_You can partially apply arguments in any order using `?` in place of missing arguments, as in `to_binary = int$(?, 2)`._

Putting it all together, we can see how the single line of code
```coconut
range(1, n+1) |> reduce$(*)
```
is able to compute the proper factorial, without using any state or loops, only higher-order functions, in true functional style. By supplying the tools we use here like partial application (`$`), pipeline-style programming (`|>`), higher-order functions (`reduce`), and operator functions (`(*)`), Coconut enables this sort of functional programming to be done cleanly, neatly, and easily.

### `case def` Method

While the iterative approach is very clean, there are still some bulky pieces—looking at the iterative version below, you can see that it takes three entire indentation levels to get from the function definition to the actual objects being returned:
```coconut
def factorial(n):
    """Compute n! where n is an integer >= 0."""
    match n:
        case 0:
            return 1
        case int() if n > 0:
            return range(1, n+1) |> reduce$(*)
    else:
        raise TypeError("the argument to factorial must be an integer >= 0")
```

By making use of [Coconut's `case def` syntax](./DOCS.md#case-functions), we can take that from three indentation levels down to two, with each case on a single line. Take a look:
```coconut
case def factorial:
    """Compute n! where n is an integer >= 0."""
    case(0) = 1
    case(int() as n if n > 0) = range(1, n+1) |> reduce$(*)

# Test cases:
-1 |> factorial |> print  # MatchError
0.5 |> factorial |> print  # MatchError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```
Copy, paste! This should work exactly like before, except now it raises `MatchError` as a fall through instead of `TypeError`. There are three major new concepts to talk about here: `case def` itself, pattern-matching function definition, and assignment function notation.

First, `case def`. A `case def` defines a function out of a series of `case(...)` lines, each of which gives the patterns to match the function's arguments against, just like the `case` statements in a `match` block. When the function is called, the cases are tried in order, and the first one that matches is the one that gets run. If none of them match, the function raises a `MatchError`. Each case here fits on one line, but a case's body can be a whole block, just like a function's: `case(...):` followed by statements, or `case(...) =` followed by a block whose last line is its value.

Second, pattern-matching function definition. The patterns in each `case(...)` line are matched against the arguments passed to the function, so `case(0)` will only match a call like `factorial(0)`, while `case(int() as n if n > 0)` will match any call with a single positive `int` argument. In this case, we're also using one new pattern-matching construct, the `as` match, which matches against the pattern on the left and assigns the result to the name on the right.

Third, assignment function notation. This one's pretty straightforward. If a function (or a case) is defined with an `=` instead of a `:`, its body is an expression (or a block whose last line is one), whose value is automatically returned.

Not only can we rewrite the iterative approach using `case def`, as we did above, we can also rewrite the recursive approach, like so:
```coconut
case def factorial:
    """Compute n! where n is an integer >= 0."""
    case(0) = 1
    case(int() as n if n > 0) = n * factorial(n - 1)

# Test cases:
-1 |> factorial |> print  # MatchError
0.5 |> factorial |> print  # MatchError
0 |> factorial |> print  # 1
3 |> factorial |> print  # 6
```
Copy, paste! It should work exactly like before, except, as above, with `TypeError` replaced by `MatchError`.

**Your turn:** before we move on, let's get some more practice with `case def`. Say you're writing software for a recycling facility, which needs to know which bin each item goes in: `"aluminum"` goes in the `"metal"` bin, `"paper"` and `"cardboard"` go in the `"paper"` bin, `"plastic"` goes in the `"plastic"` bin, and anything else isn't recyclable. Write a `case def` function `bin_for` that returns the right bin for an item (or raises a `ValueError` for anything that isn't recyclable), then use it to count how many items go in each bin:
```coconut
items = ["aluminum", "plastic", "plastic", "paper", "plastic", "aluminum", "cardboard"]

# Test cases:
items |> map$(bin_for) |> multiset |> print  # multiset({'plastic': 3, 'metal': 2, 'paper': 2})
bin_for("banana peel")  # ValueError
```
_Hint: in a pattern, `"paper" | "cardboard"` matches either `"paper"` or `"cardboard"`, and a last case like `case(item):` matches anything that the cases before it didn't._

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
Since the last case doesn't have a value to return, it's written with a `:` and a block, just like a normal `def`. Notice also that we didn't need to keep any counts ourselves: `map$(bin_for)` turns the items into bins, and Coconut's built-in [`multiset`](./DOCS.md#multiset) (a [`collections.Counter`](https://docs.python.org/3/library/collections.html#collections.Counter) that also supports set operations) does the counting.

</details>

## Case Study 2: `quick_sort`

In the second case study, we will be implementing the [quick sort algorithm](https://en.wikipedia.org/wiki/Quicksort). We will implement two versions: first, a `quick_sort` function that takes in a list and outputs a list, and second, a `quick_sort` function that takes in an iterator and outputs an iterator.

### Sorting a Sequence

First up is `quick_sort` for lists. We're going to use a recursive pattern-matching approach to tackle this problem—a similar approach to the `case def` version of `factorial` we wrote, with one case for the empty list and one case for everything else. Without further ado, here's our implementation of `quick_sort` for lists:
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
Copy, paste! Two new features here: head-tail pattern-matching and `where` statements.

First, `where` statements are extremely straightforward. In fact, I bet you've already figured out what they do from the code above. A `where` statement is just a way to compute something in the context of some set of assignment statements.

Second, head-tail pattern-matching, which you can see here as `[head] + tail`, simply follows the form of a list or tuple added to a variable. When this appears in any pattern-matching context, the value being matched against will be treated as a sequence, the list or tuple matched against the beginning of that sequence, and the rest of it bound to the variable. In this case, we use the head-tail pattern to remove the head so we can use it as the pivot for splitting the rest of the list.

### Sorting an Iterator

Now it's time to try `quick_sort` for iterators. Our method for tackling this problem is going to be a combination of the recursive and iterative approaches we used for the `factorial` problem, in that we're going to be lazily building up an iterator, and we're going to be doing it recursively. Here's the code:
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
Copy, paste! This `quick_sort` algorithm uses a bunch of new constructs, so let's go over them.

First, the `::` operator, which appears here both in pattern-matching and by itself. In essence, the `::` operator is lazy `+` for iterators. On its own, it takes two iterators and concatenates, or chains, them together, and it does this lazily, not evaluating anything until it's needed, so it can be used for making infinite iterators. In pattern-matching, it inverts that operation, destructuring the beginning of an iterator into a pattern, and binding the rest of that iterator to a variable.

Which brings us to the second new thing, `match ... in ...` notation. The notation
```coconut
match pattern in item:
    <body>
else:
    <else>
```
is shorthand for
```coconut
match item:
    case pattern:
        <body>
else:
    <else>
```
that avoids the need for an additional level of indentation when only one `match` is being performed.

The third new construct is the [Coconut built-in `reiterable`](./DOCS.md#reiterable). There is a problem in doing immutable functional programming with Python iterators: whenever an element of an iterator is accessed, it's lost. `reiterable` solves this problem by allowing the iterable it's called on to be iterated over multiple times while still yielding the same result each time.

Finally, although it's not a new construct, since it exists in Python 3, the use of `yield from` here deserves a mention. In Python, `yield` is the statement used to construct iterators, functioning much like `return`, with the exception that multiple `yield`s can be encountered, and each one will produce another element. `yield from` is very similar, except instead of adding a single element to the produced iterator, it adds another whole iterator.

Putting it all together, here's our `quick_sort` function again:
```coconut
def quick_sort(l):
    """Sort the input iterator using the quick sort algorithm."""
    match [head] :: tail in l:
        tail = reiterable(tail)
        yield from quick_sort(left) :: [head] :: quick_sort(right) where:
            left = (x for x in tail if x < head)
            right = (x for x in tail if x >= head)
    # By yielding nothing if the match falls through, we implicitly return an empty iterator.
```

The function first attempts to split `l` into an initial element and a remaining iterator. If `l` is the empty iterator, that match will fail, and it will fall through, yielding the empty iterator (that's how the function handles the base case). Otherwise, we make a copy of the rest of the iterator, and yield the join of (the quick sort of all the remaining elements less than the initial element), (the initial element), and (the quick sort of all the remaining elements greater than the initial element).

The advantages of the basic approach used here, heavy use of iterators and recursion, as opposed to the classical imperative approach, are numerous. First, our approach is more clear and more readable, since it is describing _what_ `quick_sort` is instead of _how_ `quick_sort` could be implemented. Second, our approach is _lazy_ in that our `quick_sort` won't evaluate any data until it needs it. Finally, and although this isn't relevant for `quick_sort` it is relevant in many other cases, an example of which we'll see later in this tutorial, our approach allows for working with _infinite_ series just like they were finite.

And Coconut makes programming in such an advantageous functional approach significantly easier. In this example, Coconut's pattern-matching lets us easily split the given iterator, and Coconut's `::` iterator joining operator lets us easily put it back together again in sorted order.

## Case Study 3: `vector` Part I

In the next case study, we'll be doing something slightly different—instead of defining a function, we'll be creating an object. Specifically, we're going to try to implement an immutable n-vector that supports all the basic vector operations.

In functional programming, it is often very desirable to define _immutable_ objects, those that can't be changed once created—like Python's strings or tuples. Like strings and tuples, immutable objects are useful for a wide variety of reasons:
- they're easier to reason about, since you can be guaranteed they won't change,
- they're hashable and pickleable, so they can be used as keys and serialized,
- they're significantly more efficient since they require much less overhead,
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

Copy, paste! This example shows the basic syntax of `data` statements:
```coconut
data <name>(<attributes>):
    <body>
```
where `<name>` and `<body>` are the same as the equivalent `class` definition, but `<attributes>` are the different attributes of the data type, in order that the constructor should take them as arguments. In this case, `vector2` is a data type of two attributes, `x` and `y`, with one defined method, `__abs__`, that computes the magnitude. As the test cases show, we can then create, print, but _not modify_ instances of `vector2`.

One other thing to call attention to here is the use of the [Coconut built-in `fmap`](./DOCS.md#fmap). `fmap` allows you to map functions over algebraic data types. Coconut's `data` types do support iteration, so the standard `map` works on them, but it doesn't return another object of the same data type. In this case, `fmap` is simply `map` plus a call to the object's constructor.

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

Copy, paste! The big new thing here is how to write `data` constructors. Since `data` types are immutable, `__init__` construction won't work. Instead, a different special method `__new__` is used, which must return the newly constructed instance, and unlike most methods, takes the class not the object as the first argument. Since `__new__` needs to return a fully constructed instance, in almost all cases it will be necessary to access the underlying `data` constructor. To achieve this, Coconut provides the [built-in `makedata` function](./DOCS.md#makedata), which takes a data type and calls its underlying `data` constructor with the rest of the arguments.

In this case, the constructor has two cases, so we define it with a `case def`, just like `factorial`: a method can be a `case def` like any other function, with its first argument (here, the class `cls`) in each of its cases. The first case checks whether nothing but another `vector` was passed, in which case it returns that. Otherwise, the second case returns the result of passing the arguments to the underlying constructor, the form of which is `vector(*pts)`, since that is how we declared the data type.

One important pitfall that's worth pointing out here: in this case, you must use `` v `isinstance` vector `` rather than `vector() as v`, since, as we'll see later, patterns like `vector()` behave differently for `data` types than normal classes. In this case, `vector()` would only match a _zero-length_ vector, not just any vector.

The other new construct used here is the `|*>`, or star-pipe, operator, which functions exactly like the normal pipe, except that instead of calling the function with one argument, it calls it with as many arguments as there are elements in the sequence passed into it. The difference between `|>` and `|*>` is exactly analogous to the difference between `f(args)` and `f(*args)`.

### n-Vector Methods

Now that we have a constructor for our n-vector, it's time to write its methods. First up is `__abs__`, which should compute the vector's magnitude. This will be slightly more complicated than with the 2-vector, since we have to make it work over an arbitrary number of `pts`. Fortunately, we can use Coconut's pipeline-style programming and partial application to make it simple:
```coconut
    def __abs__(self) =
        """Return the magnitude of the vector."""
        self.pts |> map$(.**2) |> sum |> (.**0.5)
```
The basic algorithm here is map square over each element, sum them all, then square root the result. The one new construct here is the `(.**2)` and `(.**0.5)` syntax, which are effectively equivalent to `(x => x**2)` and `(x => x**0.5)`, respectively (though the `(.**2)` syntax produces a pickleable object). This syntax works for all [operator functions](./DOCS.md#operator-functions), so you can do things like `(1-.)` or `(cond() or .)`.

Next up is vector addition. The goal here is to add two vectors of equal length by adding their components. To do this, we're going to make use of Coconut's ability to perform pattern-matching, or in this case destructuring assignment, to data types, like so:
```coconut
    def __add__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        """Add two vectors together."""
        map((+), self.pts, other_pts) |*> vector
```

There are a couple of new constructs here, but the main notable one is the pattern-matching `vector(*other_pts)` which showcases the syntax for pattern-matching against data types: it mimics exactly the original `data` declaration of that data type. In this case, `vector(*other_pts)` will only match a vector, raising a `MatchError` otherwise, and if it does match a vector, will assign the vector's `pts` attribute to the variable `other_pts`.

Notice also that, since `__add__` only has one case, we didn't need a `case def` for it: any function definition can use patterns in place of its arguments, which makes it work just like a `case def` with that one case.

Next is vector subtraction, which is just like vector addition, but with `(-)` instead of `(+)`:
```coconut
    def __sub__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        """Subtract one vector from another."""
        map((-), self.pts, other_pts) |*> vector
```

One thing to note here is that unlike the other operator functions, `(-)` can either mean negation or subtraction, the meaning of which will be inferred based on how many arguments are passed, 1 for negation, 2 for subtraction. To show this, we'll use the same `(-)` function to implement vector negation, which should simply negate each element:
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

The first thing to note here is that unlike with addition and subtraction, where we wanted to raise an error if the vector match failed, here, we want to do scalar multiplication if the match fails, so instead of putting the pattern right in the `def`, we use a `case def` with a second case for anything that isn't a vector. The first case's body is a block, which first checks that the two vectors have the same length, and then gives the dot product on its last line. The second thing to note here is the combination of pipeline-style programming, partial application, operator functions, and higher-order functions we're using to compute the dot product and scalar multiple. For the dot product, we map multiplication over the two vectors, then sum the result. For the scalar multiple, we take the original points, map multiplication by the scalar over them, then use them to make a new vector.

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

Copy, paste! Now that was a lot of code. But looking it over, it looks clean, readable, and concise, and it does precisely what we intended it to do: create an algebraic data type for an immutable n-vector that supports the basic vector operations. And we did the whole thing without needing any imperative constructs like state or loops—pure functional programming.

## Case Study 4: `vector_field`

For the next case study, instead of me writing the code, and you looking at it, you'll be writing the code—of course, I won't be looking at it, but I will show you how I would have done it after you give it a shot by yourself.

_The bonus challenge for this section is to write each of the functions we'll be defining in just one line. Try using assignment functions to help with that!_

First, let's introduce the general goal of this case study. We want to write a program that will allow us to produce infinite vector fields that we can iterate over and apply operations to. And in our case, we'll say we only care about vectors with positive components.

Our first step, therefore, is going to be creating a field of all the points with positive `x` and `y` values—that is, the first quadrant of the `x-y` plane, which looks something like this:
```
...

(0,2)   ...

(0,1)   (1,1)   ...

(0,0)   (1,0)   (2,0)   ...
```

But since we want to be able to iterate over that plane, we're going to need to linearize it somehow, and the easiest way to do that is to split it up into diagonals, and traverse the first diagonal, then the second diagonal, and so on, like this:
```
(0, 0), (1, 0), (0, 1), (2, 0), (1, 1), (0, 2), ...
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

Now that we've created our diagonal lines, we need to join them together to make the full linearized plane, and to do that we're going to write the function `linearized_plane()`. `linearized_plane` should produce an iterator that goes through all the points in the plane, in order of all the points in the first `diagonal(0)`, then the second `diagonal(1)`, and so on. `linearized_plane` is going to be, by necessity, an infinite iterator, since it needs to loop through all the points in the plane, which have no end. To help you accomplish this, remember that the `::` operator is lazy, and won't evaluate its operands until they're needed, which means it can be used to construct infinite iterators. When you're done, check your work against my solution below.

Tests:
```coconut
# Note: these tests use $[] notation, which we haven't introduced yet
#  but will introduce later in this case study; for now, just run the
#  tests, and make sure you get the same result as is in the comment
linearized_plane()$[0] |> print  # (0, 0)
linearized_plane()$[:3] |> list |> print  # [(0, 0), (0, 1), (1, 0)]
```

_Hint: instead of defining the function as `linearized_plane()`, try defining it as `linearized_plane(n=0)`, where `n` is the diagonal to start at, and use recursion to build up from there._

<details>
<summary>Show solution</summary>

That was a little bit rougher than the first one, but hopefully still not too bad. Let's compare to my solution:
```coconut
def linearized_plane(n=0) = diagonal_line(n) :: linearized_plane(n+1)
```
As you can see, it's a very fundamentally simple solution: just use `::` and recursion to join all the diagonals together in order.

</details>

### `vector_field`

Now that we have a function that builds up all the points we need, it's time to turn them into vectors, and to do that we'll define the new function `vector_field()`, which should turn all the tuples in `linearized_plane` into vectors, using the n-vector class we defined earlier.

Tests:
```coconut
# You'll need to bring in the vector class from earlier to make these work
vector_field()$[0] |> print  # vector(*pts=(0, 0))
vector_field()$[2:3] |> list |> print  # [vector(*pts=(1, 0))]
```

_Hint: Remember, the way we defined vector it takes the components as separate arguments, not a single tuple. You may find the [Coconut built-in `starmap`](./DOCS.md#starmap) useful in dealing with that._

<details>
<summary>Show solution</summary>

We're making good progress! Before we move on, check your solution against mine:
```coconut
def vector_field() = linearized_plane() |> starmap$(vector)
```
All we're doing is taking our `linearized_plane` and mapping `vector` over it, but using `starmap` instead of `map` so that `vector` gets called with each element of the tuple as a separate argument.

</details>

### Applications

Now that we've built all the functions we need for our vector field, it's time to put it all together and test it. Feel free to substitute in your versions of the functions below:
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

def diagonal_line(n) = range(n+1) |> map$(i => (i, n-i))
def linearized_plane(n=0) = diagonal_line(n) :: linearized_plane(n+1)
def vector_field() = linearized_plane() |> starmap$(vector)

# Test cases:
diagonal_line(0) `isinstance` (list, tuple) |> print  # False (should be an iterator)
diagonal_line(0) |> list |> print  # [(0, 0)]
diagonal_line(1) |> list |> print  # [(0, 1), (1, 0)]
linearized_plane()$[0] |> print  # (0, 0)
linearized_plane()$[:3] |> list |> print  # [(0, 0), (0, 1), (1, 0)]
vector_field()$[0] |> print  # vector(*pts=(0, 0))
vector_field()$[2:3] |> list |> print  # [vector(*pts=(1, 0))]
```

Copy, paste! Once you've made sure everything is working correctly if you substituted in your own functions, take a look at the last 4 tests. You'll notice that they use a new notation, similar to the notation for partial application we saw earlier, but with brackets instead of parentheses. This is the notation for iterator slicing. Similar to how partial application was lazy function calling, iterator slicing is _lazy sequence slicing_. Like with partial application, it is helpful to think of `$` as the _lazy-ify_ operator, in this case turning normal Python slicing, which is evaluated immediately, into lazy iterator slicing, which is evaluated only when the elements in the slice are needed.

With that in mind, now that we've built our vector field, it's time to use iterator slicing to play around with it. Try doing something cool to our vector fields like
- create a `magnitude_field` where each point is that vector's magnitude
- combine entire vector fields together with `map` and the vector addition and multiplication methods we wrote earlier

then use iterator slicing to take out portions and examine them.

## Case Study 5: `vector` Part II

For some of the applications you might want to use your `vector_field` for, it might be desirable to add some useful methods to our `vector`. In this case study, we're going to be focusing on one in particular: `.angle`.

`.angle` will take one argument, another vector, and compute the angle between the two vectors. Mathematically, the formula for the angle between two vectors is the dot product of the vectors' respective unit vectors. Thus, before we can implement `.angle`, we're going to need `.unit`. Mathematically, the formula for the unit vector of a given vector is that vector divided by its magnitude. Thus, before we can implement `.unit`, and by extension `.angle`, we'll need to start by implementing division.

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

This one is going to be a little bit more complicated. For starters, the mathematical formula for the angle between two vectors is the `math.acos` of the dot product of those vectors' respective unit vectors, and recall that we already implemented the dot product of two vectors when we wrote `__mul__`. So, `.angle` should take `self` as the first argument and `other` as the second argument, and if `other` is a vector, use that formula to compute the angle between `self` and `other`, or if `other` is not a vector, `.angle` should raise a `MatchError`. To accomplish this, we're going to want to use destructuring assignment to check that `other` is indeed a `vector`.

Tests:
```coconut
import math
vector(2, 0).angle(vector(3, 0)) |> print  # 0.0
print(vector(1, 0).angle(vector(0, 2)), math.pi/2)  # should be the same
vector(1, 2).angle(5)  # MatchError
```

_Hint: Look back at how we checked whether the argument to `factorial` was an integer using pattern-matching._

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
_One note of warning here: be careful not to leave a blank line when substituting in your methods, or the interpreter will cut off the code for the `vector` there. This isn't a problem in normal Coconut code, only here because we're copy-and-pasting into the command line._

Copy, paste! If everything is working, you can try going back to playing around with `vector_field` [applications](#applications) using our new methods.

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
Copy, paste! Each variant is an ordinary `data` type, just like our `vector` from earlier, so we can construct them, print them, and pattern-match on them. And every variant is a `Tree`, so `` Leaf(10) `isinstance` Tree `` is `True`. Notice that we wrote `Leaf(10)`, not `Tree.Leaf(10)`: the variants are defined right next to `Tree`, just as if their `data` statements had been written outside of it.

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
Copy, paste! Notice how the patterns mirror the definition of `Tree` exactly: to take apart a `Node(l, r)`, we just write the pattern `Node(l, r)`.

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

So far in this case study, we've pattern-matched on a function's arguments, which is what `case def` is for. But sometimes you'll want to pattern-match on some other value, like one you've computed. For that, there's the `match` _expression_, which looks like a `match` block, except that each `case` gives a value after an `=`, just like an assignment function or a `case(...) =` line does, rather than running statements. The whole `match` evaluates to the value of the first `case` that matches (raising a `MatchError` if none do, unless there's a `case _ =` at the end to fall back on). A `match` expression can go on the right-hand side of an assignment, after `return`, or, as here, as the body of an assignment function, where it matches on the list of a tree's leaves:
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
Copy, paste! So when you're matching on a function's arguments, as with `size` and `leaves`, use `case def`, and when you need to compute a value by pattern-matching on anything else, use a `match` expression, anywhere you'd assign or return that value.

### Sharing Methods with `with:`

Since every variant is a `Tree`, a method that every tree should have can go in `Tree` itself. That's what a `with:` block at the end of a `union` is for: it's the body of the union itself, the class `Tree`, which every variant inherits from. For example, here's `Tree` again, this time with a `mirror` method that flips a tree from left to right:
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
Node(Leaf(1), Leaf(2)).mirror() |> leaves |> list |> print  # [2, 1]
```
Copy, paste! A method can be a `case def`, as we saw with `vector`'s `__mul__`, and since `self` is always one of the variants, `mirror`'s cases can pattern-match on it just like `size` does: a `Node` is mirrored by swapping (and mirroring) its subtrees, and any other tree is its own mirror image. And `Empty()`, `Leaf(n)`, and `Node(l, r)` all have a `mirror` method, since they all inherit it from `Tree`. (A variant can still define its own version of a method in its own body, as in `data Node(l, r):` followed by an indented `def mirror(self) = ...`, which then takes precedence over the one in `with:`.)

Notice, though, which names the `union` defines: only `Tree` and its variants, `Empty`, `Leaf`, and `Node`. `mirror` is a method of `Tree`, defined in its body, not a function of its own. That's why everything in a `union` other than its variants has to go in its `with:` block (and Coconut will tell you if you put, say, a method outside of it): so that it's always clear what's a variant and what's a part of `Tree`.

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
Then compile it with Coconut's [Pyright integration](./DOCS.md#pyright-integration) (which requires installing Pyright, e.g. with `pip install coconut[pyright]`):
```
coconut tree.coco --pyright
```
and Pyright will tell you exactly what's missing:
```
tree.coco:7: error: not every union variant is handled (unhandled: Node) [reportArgumentType]
    case def depth:
```
(MyPy works too: install `coconut[mypy]` and pass `--mypy` instead.)
That is, `depth` doesn't handle `Node`. Add the missing case,
```coconut
    case(Node(l, r)) = 1 + max(depth(l), depth(r))
```
and the error goes away.

The same check applies to every `case def` whose `type(...)` signature takes a `union`, and to every `match` on one (including `match` expressions), so if you later add a fourth variant to `Tree`, your type checker will point out every function that needs to handle it. For more on what Coconut checks and when, see the documentation on [exhaustiveness checking](./DOCS.md#exhaustiveness-checking).

Finally, a `union`'s variants don't all have to be `data` types: they can also be classes, or even other `union`s, whose own variants are then variants of both (so a case that matches the inner `union` handles all of them). For all the details, see the documentation on [`union`](./DOCS.md#union).

## Filling in the Gaps

And with that, this tutorial is out of case studies—but that doesn't mean Coconut is out of features! In this last section, we'll touch on some of the other useful features of Coconut that we managed to miss in the case studies.

### Lazy Lists

First up is lazy lists. Lazy lists are lazily-evaluated lists, similar in their laziness to Coconut's `::` operator, in that any expressions put inside a lazy list won't be evaluated until that element of the lazy list is needed. The syntax for lazy lists is exactly the same as the syntax for normal lists, but with "banana brackets" (`(|` and `|)`) instead of normal brackets, like so:
```coconut
abc = (| a, b, c |)
```

Unlike Python iterators, lazy lists can be iterated over multiple times and still return the same result.

Unlike Python lists, however, using a lazy list, it is possible to define the values used in the following expressions as needed without raising a `NameError`:

```coconut
abcd = (| d(a), d(b), d(c) |)  # a, b, c, and d are not defined yet
def d(n) = n + 1

a = 1
abcd$[0]
b = 2
abcd$[1]
c = 3
abcd$[2]
```

### Infinite Iterators

Laziness is what lets Coconut work with infinite iterators just like finite ones, as we saw in the `vector_field` case study. For example, here's an infinite iterator of all the integers starting from `n`, built up with `::`, which only ever computes as much of itself as you ask for:
```coconut
def count_from(n) = (n,) :: count_from(n + 1)

count_from(5)$[:5] |> list |> print  # [5, 6, 7, 8, 9]
```

Iterator slicing can even take negative indices, which normal Python iterators can't do at all:
```coconut
iter("abc")$[-1] |> print  # c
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

All of these are lazy, so they work even on infinite iterators. For example, here are all the running totals of `1, 2, 3, ...` that are less than 20, using the infinite iterator `count(1)` and `takewhile`:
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

Next is function composition. In Coconut, this is primarily accomplished through the `f1 ..> f2` operator, which takes two functions and composes them, creating a new function equivalent to `(*args, **kwargs) => f2(f1(*args, **kwargs))`. This can be useful in combination with partial application for piecing together multiple higher-order functions, like so:
```coconut
zipsum = zip ..> map$(sum)
```

_While `..>` is generally preferred, if you'd rather use the more traditional mathematical function composition ordering, you can get that with the `<..` operator._

If the composed functions are wrapped in parentheses, arguments can be passed into them:
```coconut
def plus1(x) = x + 1
def square(x) = x * x

(square ..> plus1)(3) == 10  # True
```

Functions of different arities can be composed together, as long as they are in the correct order. If they are in the incorrect order, a `TypeError` will be raised. In this example we will compose a unary function with a binary function:
```coconut
def add(n, m) = n + m  # binary function
def square(n) = n * n  # unary function

(square ..> add)(3, 1)    # Raises TypeError: square() takes exactly 1 argument (2 given)
(add ..> square)(3, 1)    # 16
```

Another useful trick with function composition involves composing a function with a higher-order function:
```coconut
# Our higher-order function, which returns another function
def inc_or_dec(t) = (.+1) if t else (.-1)

def square(n) = n * n

square_inc = inc_or_dec(True) ..> square
square_dec = inc_or_dec(False) ..> square
square_inc(4)  # 25
square_dec(4)  # 9
```

_Note: Coconut also supports the function composition operators `..`, `..*>`, `<*..`, `..**>`, and `<**..`._

### Implicit Partials

Another useful Coconut feature is implicit partials. Coconut supports a number of different "incomplete" expressions that will evaluate to a function that takes in the part necessary to complete them, that is, an implicit partial application function. The different allowable expressions are:
```coconut
.attr
.method(args)
func$
seq[]
iter$[]
.[slice]
.$[slice]
```

For a full explanation of what each implicit partial does, see Coconut's documentation on [implicit partials](./DOCS.md#implicit-partial-application).

### Point-Free Helpers

Together with function composition and partial application, a handful of built-in higher-order functions make it possible to define many functions without ever naming their arguments, a style known as _point-free_ programming. The most powerful of these is [`lift`](./DOCS.md#lift-and-lift_apart), which "lifts" a function so that it takes functions as its arguments, such that `lift(f)(g, h)(x)` is `f(g(x), h(x))`:
```coconut
mean = lift(/)(sum, len)

mean([1, 2, 3, 6]) |> print  # 3.0
```
Here `mean(xs)` is `sum(xs) / len(xs)`, but we never had to mention `xs`. (As with `reduce$(*)`, when an operator function is the only argument to a function, the call's parentheses can double as the operator function's.)

Since `lift(f)` is just a function, it also works with infix notation, which reads nicely when lifting a function of two arguments:
```coconut
min_and_max = min `lift(,)` max

range(10) |> min_and_max |> print  # (0, 9)
```
Here `(,)` is the operator function for making a tuple, so `min_and_max(xs)` is `(min(xs), max(xs))`.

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

Finally, `const(x)` makes a function that always returns `x`, `flip(f)` reverses the order of `f`'s arguments, and `call(f, *args)` calls `f(*args)`:
```coconut
[1, 2, 3] |> map$(const(0)) |> list |> print  # [0, 0, 0]
flip(pow)(2, 3) |> print  # 9
[(+), (*)] |> map$(call$(?, 3, 4)) |> list |> print  # [7, 12]
```

Together, these give us versions of the classic S, K, and I combinators from [combinatory logic](https://en.wikipedia.org/wiki/Combinatory_logic), where `S(f, g)(x)` is `f(x, g(x))`:
```coconut
I = ident
K = const
def S(f, g) = lift(f)(ident, g)

S((+), (.*2))(5) |> print  # 15
```

Putting it all together, here's a point-free solution to a classic coding challenge: find the largest difference `xs[j] - xs[i]` where `i < j` and `xs[i] < xs[j]`, or `-1` if there isn't one.
```coconut
max_diff = (
    ident `lift(zip)` scan$(min)
    ..> starmap$(-)
    ..> filter$(.!=0)
    ..> reduce$(max, ?, -1)
)

max_diff([7, 1, 4, 5]) |> print  # 4
max_diff([5, 4, 3]) |> print  # -1
```
Step by step: since `scan$(min)` gives the smallest number seen so far, ``ident `lift(zip)` scan$(min)`` pairs each number with the smallest number up to that point. Then `starmap$(-)` subtracts the two, `filter$(.!=0)` drops the zeros (where no earlier number was smaller), and `reduce$(max, ?, -1)` takes the largest difference left, starting from `-1` in case there isn't one.

**Your turn:** Haskell has a handy combinator called `on`, where `on(b, u)` is the function `(x, y) => b(u(x), u(y))`. For example, `on((==), len)` checks whether two things have the same length. Define `on` without naming `x` or `y`. _Hint: `f ..*> g` is like `f ..> g`, except that it passes the tuple returned by `f` to `g` as separate arguments._
```coconut
# Test cases:
on((==), len)("ab", "cd") |> print  # True
on((+), abs)(-1, -2) |> print  # 3
```

<details>
<summary>Show solution</summary>

```coconut
def on(b, u) = (,) ..> map$(u) ..*> b
```
`(,)` packs `x` and `y` into a tuple, `map$(u)` applies `u` to both, and `..*>` passes the results to `b` as two separate arguments.

</details>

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

### Type Annotations

For many people, one of the big downsides of Python is the fact that it is dynamically-typed. In Python, this problem is addressed by static type checkers like [Pyright](https://github.com/microsoft/pyright) and [MyPy](http://mypy-lang.org/), which can check Python-3-style type annotations such as
```coconut_python
def plus1(x: int) -> int:
    return x + 1
a: int = plus1(10)
```

Unfortunately, in Python, such type annotation syntax only exists in Python 3. Not to worry in Coconut, however, which compiles Python-3-style type annotations to universally compatible type comments. Not only that, but Coconut has built-in [Pyright](./DOCS.md#pyright-integration) and [MyPy](./DOCS.md#mypy-integration) integration for automatically type-checking your code, and its own [enhanced type annotation syntax](./DOCS.md#enhanced-type-annotation) for more easily expressing complex types, like so:
```coconut
def int_map(
    f: int -> int,
    xs: int$[],
) -> int[] =
    xs |> map$(f) |> list
```
Here, `int -> int` is a function from an `int` to an `int`, `int$[]` is any iterable of `int`s, and `int[]` is a sequence of `int`s, such as a list. Coconut's type syntax also has `(int; str)` for a tuple of an `int` and a `str`, and `int?` for an `int` or `None`, so you'll rarely need to import any of those from `typing`.

### Checking Your Code

Coconut can check your code for a lot more than just syntax errors:
- **`--strict`** enables a set of style checks (like the ban on Python `lambda` that we mentioned earlier) and turns all of Coconut's warnings into errors. We recommend always using `--strict` for new code.
- **`--pure`** additionally enforces functional programming norms: no variable reassignment (including rebinding a name on every iteration of a loop, so use comprehensions, built-ins like `map` and `reduce`, or recursion instead of loops), no mutating objects, and (when type-checking) every `match` block with `case`s and every `case def` with a `type(...)` signature must handle every possible value. It's optional, but if you want to write purely functional code, `--pure` will keep you honest.
- **`--pyright`** runs [Pyright](https://github.com/microsoft/pyright) on the compiled code, mapping any errors back to your Coconut source, which is how you get the [exhaustiveness checking](#exhaustiveness-checking) we saw in the last case study. (MyPy works too, with `--mypy`.)

You can also turn on any of these for a whole project in your `pyproject.toml`:
```toml
[tool.coconut]
strict = true
```

And to have your editor check your code as you type, Coconut comes with a [language server](./DOCS.md#language-server) that works with most editors.

### Further Reading

And that's it for this tutorial! But that's hardly it for Coconut. All of the features examined in this tutorial, as well as a bunch of others, are detailed in Coconut's [documentation](./DOCS.md). A few more that are worth knowing about: [anonymous namedtuples](./DOCS.md#anonymous-namedtuples) like `(x=1, y=2)`, [keyword argument name elision](./DOCS.md#keyword-argument-name-elision) (`f(x=)` for `f(x=x)`), [statement lambdas](./DOCS.md#statement-lambdas), pattern-matching [`for` loops](./DOCS.md#match-for) and [comprehensions](./DOCS.md#match-comprehensions), [multidimensional array literals](./DOCS.md#multidimensional-array-literalconcatenation-syntax) like `[1, 2;; 3, 4]`, [custom operators](./DOCS.md#custom-operators), and [`copyclosure` functions](./DOCS.md#copyclosure-functions).

If you're having an AI assistant write Coconut for you, point it at Coconut's [guide for AI assistants](https://coconut.readthedocs.io/en/master/llms.txt) (also available by running `coconut --ai-docs`), which covers idiomatic Coconut style and common pitfalls.

Also, if you have any other questions not covered in this tutorial, feel free to [raise an issue on GitHub](https://github.com/evhub/coconut/issues/new)!

Finally, Coconut is a new, growing language, and if you'd like to get involved in the development of Coconut, all the code is available completely open-source on Coconut's [GitHub](https://github.com/evhub/coconut). Contributing is as simple as forking the code, making your changes, and proposing a pull request! See Coconut's [contributing guidelines](./CONTRIBUTING.md) for more information.
