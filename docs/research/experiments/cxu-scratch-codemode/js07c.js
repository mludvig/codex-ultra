text('C1');
tools.exec_command({cmd: 'sleep 2; echo unawaited > /tmp/cxu-scratch-codemode/unawaited.txt'});
exit();
text('C2 should not appear');
