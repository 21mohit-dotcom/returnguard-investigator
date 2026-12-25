# 8. The language model is one replaceable function, with code on both sides

**Decision.** A version's judgement is a function that returns either an assessment or a request for a
model. The Worker sends the request, and calls the function again with the answer. The model has no
tools, no database and no memory. ([How it works](../language-model.md))

**Why not an agent that picks its own tools?** The Worker has four short reads that take milliseconds,
so there is nothing to gain by choosing between them. Always reading all of them makes cases
comparable, and a customer's text cannot talk the model out of looking something up.

**Why not a framework?** What we need from one is a single HTTP request and a check of the reply. Both
providers speak the same protocol.

**Also decided.**
- A request to a model is its own step, outside any database transaction. It can take minutes, and a
  case must not stay locked that long. The answer is saved as a checkpoint, so a crash afterwards does
  not ask again.
- The judgement stays a pure function of the evidence and the answers. That makes it safe to repeat
  after a crash, and easy to test without a model.
- The model's name is part of the version. If the model could be changed in a setting, a measured version
  would become an unmeasured one without anyone noticing.
- A comparison needs at least 100 cases to count. A try-out on ten can look perfect by luck.

**Cost.** One round trip more in the code than calling a model directly. A model that judges in one go
cannot ask for more evidence. If a later version needs that, the request type is the place to add it.
