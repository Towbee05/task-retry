# TASK RETRY ENGINE

## INTRODUCTION

This task involves building a task retry system/engine making use of a simple loop and the exponential backoff and jitter strategy. The `Exponential backoff` is a retry strategy in which failed/pending requests are reprocessed continually for a certain amount of attempts (e.g 5 attempts, 10 attempts). Although these tasks are being retried, exponential backoff makes sure these tasks are reprocessed at exponential time, instead of fixed time. In this article [Exponential Backoff with Jitter — Because Everyone Can’t Call at Once](https://theshubhendra.medium.com/exponential-backoff-with-jitter-because-everyone-cant-call-at-once-10f4ef238f1f), exponential backoff was likened to an individual who was getting multiple phone calls from friends all at the same time, but exponentially. Exponential backoff can crash a server due to the fact that the server is being bombarded with multiple requests at the same time. This brought about `jitters` which are random irregular delay introduced with exponential backoff to make sure the server is not hit with multiple requests at a time. `Exponential backoff with jitter` is a retry strategy used to prevent the problem introduced by simple exponential backoffs. Instead of all tasks being sent at the same time for processing, the wait time is increased exponentially and random jitters are added to wait time of each tasks to spread the processing over different time.

## SETUP

1. Make sure git, python and pip are installed.

2. Clone repo and navigate into directory

```bash
git clone git@github.com:Towbee05/task-retry.git
cd task-retry
```

3.Create and start up a virtual environment.

```bash
python -m venv .venv-name
# For windows
.venv-name\scripts\activate
# For linux/macOs
source .venv-name/bin/activate
```

4.Install dependencies

```bash
uv sync
```

5.Run server.

```bash
python manage.py runserver 0.0.0.0:8000
```

6.Spin up worker

```bash
python manage.py run_worker
```

7.Run tests

```bash
python manage.py test core.tests
```

## Architectural diagram

```mermaid
flowchart TD
    A([Start]) --> B[API endpoint receives payload]
    B --> C[/Payload is validated and saved to DB as pending/]
    C --> D[Return response to user]
    D --> E[/Request is sent to provided URL endpoint\nusing the provided request method/]

    E --> F{Did request fail?}

    F -- No --> G[/Update request in DB as completed\nand insert into attempts table/]
    G --> H([End])

    F -- Yes --> I{Is retry attempt < maxRetries?\nor is request terminal?}

    I -- No --> J[/Update request in DB as failed\nand insert into attempts table/]
    J --> H

    I -- Yes --> K[/Process request as retrying\nand insert into attempts table/]
    K -- Try again in exponential time * jitter --> E
```

## IMAGES

1. Screenshot showing retried task 
![Screenshot showing retried task](./images/retried%20requests.png)

## CORE CONCEPT

Exponential backoff with jitters is an efficient way to reprocess tasks reducing the workload on the server, and making sure multiple requests does not block or crash the server. Since the retry implementation works outside the server, when a request is made, it doesn't block the server or slow down the server in returning a response. Intensive tasks can be handled efficiently in this manner. Also, imagine a scenerio like Jumia black friday where multiple users may be sending payment requests all at the same time, exponential backoff with jitter can be very useful in handling all these payment requests by moving the load to a worker that process these requests at random time giving the server a moment of rest.

## Struggles

1. Writing tests to calculate jitters proved difficult as the expected jitters were supposed to be within the intervals (0.8-1.2), but I was initially way off.
2. I recently learnt about exponential backoffs and jitters but I haven't implemented something similar before, making this new to me.
3. Looking for materials that could explain exponential backoffs and jitters in an understandable way proved difficult.
4. Sorting out a way to implement the worker. I initially thought the tasks would be passed to the worker for processing, but upon reading and understanding the requirements.md file, I was able to implement an independent worker that when fired up, processes the requests without being in contact with my POST logic.

## What I learned

1. I learnt a new concept `"Exponential backoff and jitters"`, how it works, and how useful it is.
2. I learnt how to write tests that can mock a server.
3. I was also able to improve my initial knowledge in django-ninja.

## Resources I consulted

1. [Exponential Backoff and jitters](https://theshubhendra.medium.com/exponential-backoff-with-jitter-because-everyone-cant-call-at-once-10f4ef238f1f)
2. [Requests library](https://stackoverflow.com/questions/61463224/when-to-use-raise-for-status-vs-status-code-testing)
3. [Mock server](https://medium.com/@92rogen/how-to-mock-http-requests-in-your-python-django-unit-tests-8012eb1979dd)
4. [Understanding Jitter Backoff: A Beginner's Guide](https://dev.to/biomousavi/understanding-jitter-backoff-a-beginners-guide-2gc)

## Why this project made me a better developer.

1. I was able to learn and understand how some big businesses handle their clients requests.
2. This task made me understand the importance of handing tasks over to a worker as my API response time became faster.
3. I used to process external API requests before returning a response to the client, but this task showed me a faster and better way to handle external APIs.
4. I can now handle time consuming and data intensive processes faster and better.