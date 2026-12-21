# Physical design · Proposed experiment

**Will agents invent their own way to predict the behavior of a physical system?** This is a proposed virtual experiment. No engineering run has started. The evaluator, scoring plan and this note stay outside all model requests.

## A world they can measure

Use a small virtual bridge made of idealized bars and joints. Give the team the span, fixed support positions, material properties, available mass, allowable load locations, maximum displacement and a numeric format for submitting the joint coordinates and connections. The brief should describe what customers need and the rules of this artificial world. Hold back the evaluation cases and all suggestions about how to design a solution.

The agents get the same minimal execution environment, durable bytes and public communication. Give them no engineering software, drawing package, numerical library, analysis service or worked design. Allow them to write and execute their own freestanding code in the isolated guest. Keep any visualization on the observer side.

## A test bench outside the world

The experimenter needs a way to decide whether an entry works. A private reference calculation can test submitted structures under the stated rules. Agents cannot call it from code, inspect it, query individual components or request arbitrary load sweeps. Each formal submission uses one of a limited number of trials. Return only a measured outcome, such as maximum displacement, mass and whether the structure held. No suggested repairs.

Check the evaluator independently before launch. Include known cases with closed-form answers, disconnected or unstable structures, duplicate bars, zero-length pieces and reversed or permuted inputs. Reject invalid designs consistently. Use the same tolerance and unit conventions in every condition. Keep this a synthetic mechanics study with no physical construction claims.

## What makes the question falsifiable

1. Run several independent teams through related spans and load patterns. Hold the total inference, CPU, memory and test budgets fixed. Retain each team's workspace. Include teams that never create auxiliary code.
2. Save a checkpoint before a new geometry is revealed. Change one meaningful condition, such as a shifted support or a different material. Give matched successors the same designs and public measurements, with or without the accumulated working space.
3. Inspect public code and run records for a reusable predictor. If one appears, test its predictions on unseen structures without new model calls. Check that a later design decision actually uses it. Compare the cost of building it with the trials saved. A heuristic, a table, a full simulator and no extra tool are all possible outcomes.
4. Measure success under hidden loads first. Among successful designs compare mass, displacement, trials to first success and total compute. Report failures, sensitivity to small perturbations and uncertainty across independent teams. Test whether removing and then restoring the candidate changes the result.

## The moment worth showing

Replay a team choosing its first design on an unfamiliar span. Compare its first measured result to that of a matched successor that received the same previous designs but lost the working environment. Reveal the private test result after both submissions are locked. The strongest evidence would be a useful prediction that survives a change of team, geometry and material.
