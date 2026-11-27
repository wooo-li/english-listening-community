// Native startup preference in the managed Mac installer.
ObjC.import('AppKit');

function run(args) {
    const zh = ObjC.unwrap($.NSLocale.preferredLanguages.firstObject).startsWith('zh');
    const text = (cn, en) => zh ? cn : en;
    const alert = $.NSAlert.alloc.init;
    alert.messageText = text('英语熏听 · 安装设置', 'English Listening · Setup');
    alert.informativeText = text('登录后会启动本机服务并查找已选音箱。', 'Start local services and find your selected speaker after sign-in.');
    alert.addButtonWithTitle(text('应用设置', 'Apply settings'));
    alert.addButtonWithTitle(text('取消', 'Cancel'));
    alert.showsSuppressionButton = true;
    const box = alert.suppressionButton;
    box.title = text('登录 Mac 后自动启动熏听', 'Start English Listening when I log in to my Mac');
    box.state = 1;
    if (args.includes('--check-default')) return String(Number(box.state));
    $.NSApplication.sharedApplication.activateIgnoringOtherApps(true);
    if (Number(alert.runModal) !== 1000) return 'cancel';
    return Number(box.state) === 1 ? 'yes' : 'no';
}
