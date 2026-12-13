import atexit
from datetime import datetime, timedelta
from enum import Enum
import hashlib
import os
import pickle
from threading import Thread
from time import sleep
import uuid
from events.pihomeevent import PihomeEventFactory
from screens.Task.taskscreen import TaskScreen
from util.phlog import PIHOME_LOGGER

class TaskStatus(Enum):
    PENDING = 1
    PRE_IN_PROGRESS = 2
    IN_PROGRESS = 3
    COMPLETED = 4
    CANCELED = 5

class TaskPriority(Enum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3

# Tasks in a terminal state are eligible for cleanup once they age out.
_TERMINAL_STATES = (TaskStatus.COMPLETED, TaskStatus.CANCELED)
FINISHED_TASK_TTL = timedelta(hours=12)

class TaskManager():
    task_store = "tasks.pihome"
    is_running = False
    task_screen = None
    thread = None

    def __init__(self):
        self.tasks = []
        atexit.register(self.serialize_tasks_on_exit)
        self.deserialize_tasks_on_start()

    def load_saved_tasks(self):
        """ 
        Saved tasks are stored in an ini file.  This method will load the saved tasks
        """
        # load task_store
        data = open(self.task_store, "r")
        # create tasks
        # add tasks to task list
        # close file
        data.close()


    def notify_state_change(self, id, state):
        # Find any task that is an EventTask and has the same state_id.  If the trigger_state matches the state, run the task
        for task in self.tasks:
            if isinstance(task, EventTask) and task.state_id == id and task.trigger_state == state:
                task.run()

    def start(self, task_screen: TaskScreen):
        if not self.is_running:
            self.is_running = True
            self.task_screen = task_screen
            self.thread = Thread(target=self.run_service, daemon=True)
            self.thread.start()
            PIHOME_LOGGER.info("Task Manager is has started")
        else:
            PIHOME_LOGGER.warn("Task Manager is already running")

    def stop(self):
        if self.is_running:
            self.is_running = False
            PIHOME_LOGGER.info("Task Manager stopped")

    def restart(self):
        PIHOME_LOGGER.info("Task Manager is restarting")
        self.stop()
        self.start()

    def serialize_tasks(self, file_path = None):
        if file_path is None:
            file_path = self.task_store
        tasks = self.tasks

        # remove any task that isn't COMPLETED
        tasks = [task for task in tasks if task.status != TaskStatus.COMPLETED]

        # remove any task that is not cacheable
        tasks = [task for task in tasks if task.cacheable == True]

        with open(file_path, 'wb') as file:
            pickle.dump(tasks, file)
        
        PIHOME_LOGGER.info("Serialized {} tasks".format(len(tasks)))

    def deserialize_tasks(self, file_path = None):
        if file_path is None:
            file_path = self.task_store
        with open(file_path, 'rb') as file:
            self.tasks = pickle.load(file)

    
    def serialize_tasks_on_exit(self):
        # remove any tasks that are not pending
        self.serialize_tasks()


    def deserialize_tasks_on_start(self):
        # if the file exists, load the tasks
        if os.path.exists(self.task_store):
            self.deserialize_tasks(self.task_store)
            PIHOME_LOGGER.info("Task manager has loaded {} from {}".format(len(self.tasks), self.task_store))

    def add_task(self, task):
        PIHOME_LOGGER.info(f"Adding Task: {task.name}")
        # make sure task doesn't already exist
        for t in self.tasks:
            if t.hash == task.hash:
                PIHOME_LOGGER.warn(f"Task already exists: {task.name}")
                return

        self.tasks.append(task)
        self.serialize_tasks()

    def remove_task(self, task):
        PIHOME_LOGGER.info(f"Removing Task: {task.name}")
        self.tasks.remove(task)
        self.serialize_tasks()

    def remove_task_by_id(self, id):
        for task in self.tasks:
            if task.id == id:
                self.tasks.remove(task)
                return True
        return False

    def get_tasks(self):
        return self.tasks

    # ── Acting on a task (prompt screen and task list) ──

    @staticmethod
    def _fire(event_json, what, task):
        if not event_json:
            return
        try:
            PihomeEventFactory.create_event_from_dict(event_json).execute_safe()
        except Exception as e:
            PIHOME_LOGGER.error(f"Task '{task.name}': {what} event failed: {e}")

    def complete_task(self, task):
        """Done: mark it completed and run its on_confirm event."""
        task.set_status(TaskStatus.COMPLETED)
        self._fire(task.on_confirm, "on_confirm", task)

    def dismiss_task(self, task):
        """Skip / dismiss: mark it canceled and run its on_cancel event."""
        task.set_status(TaskStatus.CANCELED)
        self._fire(task.on_cancel, "on_cancel", task)

    def complete_early(self, task):
        """Done before it came due. A repeating task books its next one now,
        since that normally happens when it comes due."""
        if isinstance(task, ScheduledTask):
            task.schedule_next()
        self.complete_task(task)

    def snooze_task(self, task, until):
        """Bring the task back at *until*. A snooze is not a cancel: no
        on_cancel event runs and the task keeps its name and id."""
        if isinstance(task, ScheduledTask):
            if getattr(task, "orig_start", None) is None:
                task.orig_start = task.start_time
            task.start_time = until
            task.terminated_at = None
            task.status = TaskStatus.PENDING
            self.serialize_tasks()
        else:
            # Event tasks have no time of their own: a timed one-off stands in.
            copy = ScheduledTask(task.name, task.description, until, TaskStatus.PENDING, task.priority,
                                 task.is_passive, 0, task.on_run, task.on_confirm, task.on_cancel,
                                 getattr(task, "background_image", None), cacheable=False)
            task.set_status(TaskStatus.CANCELED)
            self.add_task(copy)
        PIHOME_LOGGER.info(f"Snoozed task '{task.name}' until {until}")

    def push_task(self, task, delta):
        """Move a pending timed task later (the list's 'Push 1 h')."""
        if not isinstance(task, ScheduledTask):
            return
        if getattr(task, "orig_start", None) is None:
            task.orig_start = task.start_time
        task.start_time = max(task.start_time, datetime.now()) + delta
        self.serialize_tasks()

    def get_task_by_id(self, id):
        for task in self.tasks:
            if task.id == id:
                return task
        return None

    def process_tasks(self):
        # if task screen is open, do not process tasks
        if self.task_screen.is_open:
            return
        for task in self.tasks:
            # if Task is not a Scheduled task, skip it
            if not isinstance(task, ScheduledTask):
                continue

            if task.status == TaskStatus.PENDING or task.status == TaskStatus.IN_PROGRESS:
                if task.start_time <= datetime.now():
                    task.status = TaskStatus.PRE_IN_PROGRESS
                    if not task.is_passive:
                        self.load_task_screen(task)
                    # We want to return so that we don't process any other tasks.  This will allow the task screen to be displayed and remaining tasks will be queued 
                    return 
    
    def load_task_screen(self, task):
        self.task_screen.set_task(task)
        self.task_screen.show()

    def ack_task(self, confirm = True):
        if self.task_screen is None or not self.task_screen.is_open:
            return None
        if confirm:
            self.task_screen.confirm()
        else:
            self.task_screen.cancel()
        return self.task_screen.task.id

    def run_service(self):
        last_cleanup = datetime.now()
        while True:
            self.process_tasks()
            for task in self.tasks:
                if task.status == TaskStatus.PRE_IN_PROGRESS:
                    task.status = TaskStatus.IN_PROGRESS
                    task.run()
            if datetime.now() - last_cleanup >= timedelta(minutes=1):
                self.cleanup_finished_tasks()
                last_cleanup = datetime.now()
            sleep(1)

    def cleanup_finished_tasks(self):
        """Purge tasks that reached a terminal state more than FINISHED_TASK_TTL ago."""
        cutoff = datetime.now() - FINISHED_TASK_TTL
        before = len(self.tasks)
        self.tasks = [
            t for t in self.tasks
            if not (t.status in _TERMINAL_STATES
                    and getattr(t, "terminated_at", None) is not None
                    and t.terminated_at <= cutoff)
        ]
        removed = before - len(self.tasks)
        if removed:
            PIHOME_LOGGER.info(f"Cleaned up {removed} finished task(s) older than 12h")

    def delete_task_cache(self):
        if os.path.exists(self.task_store):
            os.remove(self.task_store)
            PIHOME_LOGGER.info(f"Deleted task cache: {self.task_store}")

    def tasks_to_json(self):
        json_tasks = []
        for task in self.tasks:
            if hasattr(task, "start_time"):
                start_time_str = task.start_time.strftime("%Y-%m-%d %H:%M:%S")
            else:
                start_time_str = None
            try:
                json_tasks.append({
                    "id": task.id,
                    "name": task.name,
                    "description": task.description,
                    "start_time": start_time_str,
                    "state_id": task.state_id if hasattr(task, "state_id") else None,
                    "trigger_state": task.trigger_state if hasattr(task, "trigger_state") else None,
                    "status": task.status.name,
                    "priority": task.priority.name
                })
            except Exception as e:
                PIHOME_LOGGER.error(f"Failed to convert task to json: {e}")
                PIHOME_LOGGER.error(f"Task: {task.name}: {task.description} with status {task.status} and priority {task.priority}")
        return json_tasks

class Task():
    """
    repeat days is a list of days of the week that the task should repeat
    """
    hash = None
    def __init__(self, name, description, status: TaskStatus, priority: TaskPriority, is_passive = False, on_run = None, on_confirm = None, on_cancel = None, background_image = None, cacheable = True):
        # set id to random hash
        self.id = str(uuid.uuid4())
        self.name = name
        self.description = description
        self.status = status
        self.priority = priority
        self.on_run = on_run
        self.is_passive = is_passive
        self.on_confirm = on_confirm
        self.on_cancel = on_cancel
        self.background_image = background_image
        self.cacheable = cacheable
        # Timestamp set when the task enters a terminal state; used for cleanup.
        self.terminated_at = None

        # create an md5 hash based on the task name, description, and start time
        trigger_key = self.start_time if hasattr(self, "start_time") else datetime.now()
        self.hash = hashlib.md5(f"{self.name}{self.description}{trigger_key}".encode()).hexdigest()

    def run(self):
        print("Task Not Implemented")


    def set_status(self, status: TaskStatus):
        self.status = status
        # getattr guard: tasks deserialized from a pickle written before
        # terminated_at existed won't have the attribute set.
        if status in _TERMINAL_STATES and getattr(self, "terminated_at", None) is None:
            self.terminated_at = datetime.now()
        TASK_MANAGER.serialize_tasks()

    
class ScheduledTask(Task):
    '''
    ScheduledTask is a task that is scheduled to run at a specific time and can repeat on specific days
    '''

    def __init__(self, name, description, start_time, status: TaskStatus, priority: TaskPriority, is_passive=False, repeat_days=0, on_run=None, on_confirm=None, on_cancel=None, background_image=None, cacheable=True):
        super().__init__(name, description, status, priority, is_passive, on_run, on_confirm, on_cancel, background_image, cacheable)
        self.start_time = start_time
        self.repeat_days = repeat_days

    def __str__(self):
        return f"Task: {self.name} - {self.description} - {self.duration} - {self.start_time} - {self.end_time} - {self.status} - {self.priority}"

    def run(self):
        PIHOME_LOGGER.info(f"Running Task: {self.name}")
        self.schedule_next()
        try:
            # if the task is passive, mark it as completed before running 
            # If the tasks restarts the pihome (etc), the task will be marked as completed
            # and the task will not be run again
            if self.is_passive:
                self.set_status(TaskStatus.COMPLETED)

            if self.on_run is not None:
                # execute_safe: tasks run on the task-manager service thread,
                # but events touch Kivy state — marshal onto the main thread.
                PihomeEventFactory.create_event_from_dict(self.on_run).execute_safe()
        except Exception as e:
            PIHOME_LOGGER.error(f"Failed to run task: {self.name} - {e}")

        # non passive tasks are marked as completed or canceled by the user in the TaskScreen
    
    def schedule_next(self):
        """Book the next occurrence of a repeating task, once.

        Runs when the task comes due, and again if a snoozed copy comes due or
        it is completed early, so it remembers it already did. The next time is
        counted from when the task was first due, not from a snoozed time."""
        if self.repeat_days > 0 and not getattr(self, "next_scheduled", False):
            self.next_scheduled = True
            base = getattr(self, "orig_start", None) or self.start_time
            next_time = base + timedelta(days=self.repeat_days)
            TASK_MANAGER.add_task(ScheduledTask(
                self.name, self.description, next_time, TaskStatus.PENDING, self.priority,
                self.is_passive, self.repeat_days, self.on_run, self.on_confirm, self.on_cancel,
                getattr(self, "background_image", None), getattr(self, "cacheable", True)))
            PIHOME_LOGGER.info(f"Scheduled next task: {self.name} for {next_time}")



class EventTask(Task):
    '''
    EventTask is a task that is triggered by a state change event somewhere in PiHome, for example, a light turning on or off in Home Assistant
    '''

    def __init__(self, name, description, state_id, trigger_state, status: TaskStatus, priority: TaskPriority, is_passive=False, on_run=None, on_confirm=None, on_cancel=None, background_image=None, cacheable=True):
        super().__init__(name, description, status, priority, is_passive , on_run, on_confirm, on_cancel, background_image, cacheable)
        self.state_id = state_id
        self.trigger_state = trigger_state

    def run(self):
        PIHOME_LOGGER.info(f"Running Task: {self.name}")
        try:
            if self.on_run is not None:
                # execute_safe: tasks run on the task-manager service thread,
                # but events touch Kivy state — marshal onto the main thread.
                PihomeEventFactory.create_event_from_dict(self.on_run).execute_safe()
        except Exception as e:
            PIHOME_LOGGER.error(f"Failed to run task: {self.name} - {e}")

        if not self.is_passive:
            TASK_MANAGER.load_task_screen(self)

# Initialize the task manager
TASK_MANAGER = TaskManager()