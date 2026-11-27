// Generate the QR on this Mac so the household address stays local.
ObjC.import("AppKit");
ObjC.import("CoreImage");
function run(argv) {
    const data = $(argv[0]).dataUsingEncoding($.NSUTF8StringEncoding);
    const qr = $.CIFilter.filterWithName("CIQRCodeGenerator");
    qr.setValueForKey(data, "inputMessage");
    qr.setValueForKey($("M"), "inputCorrectionLevel");
    const symbol = qr.valueForKey("outputImage");
    const transform = $.NSAffineTransform.transform;
    transform.scaleBy(8);
    const scale = $.CIFilter.filterWithName("CIAffineTransform");
    scale.setValueForKey(symbol, "inputImage");
    scale.setValueForKey(transform, "inputTransform");
    const pixels = scale.valueForKey("outputImage");
    const bitmap = $.NSBitmapImageRep.alloc.initWithCIImage(pixels);
    return ObjC.unwrap(bitmap.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $({})).base64EncodedStringWithOptions(0));
}
