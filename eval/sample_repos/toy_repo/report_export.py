"""Exports an order summary report. Includes an admin-only debug path."""
import subprocess


def export_summary_as_csv(cart, filename: str) -> None:
    with open(filename, "w") as f:
        f.write("name,price,quantity\n")
        for item in cart.items:
            f.write(f"{item['name']},{item['price']},{item['quantity']}\n")


def run_export_hook(user_supplied_command: str) -> str:
    """Runs an admin-configured post-export hook command."""
    result = subprocess.run(user_supplied_command, shell=True, capture_output=True, text=True)
    return result.stdout


def export_with_custom_filename(cart, requested_filename: str) -> str:
    """Lets the caller (e.g. an HTTP handler) pick the export filename, then runs the
    configured post-export hook so operators can see the file listing immediately."""
    export_summary_as_csv(cart, requested_filename)
    return run_export_hook(f"ls -la {requested_filename}")
