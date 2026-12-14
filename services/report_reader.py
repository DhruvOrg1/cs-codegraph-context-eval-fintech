def read_report(path):
    report_file = open(path, "r")
    content = report_file.read()
    return content.splitlines()
