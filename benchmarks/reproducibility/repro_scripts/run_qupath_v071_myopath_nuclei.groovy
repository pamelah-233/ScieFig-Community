// Headless REAL QuPath v0.7.1 execution of exact MyoPath2_segment.groovy Layer 3 (WatershedCellDetection)
// on HuashanMuscle HE_M2806_ROI.tiff (HE-01) and HE_M2800_ROI.tiff!
import qupath.lib.images.ImageData
import qupath.lib.images.ImageData.ImageType
import qupath.lib.images.servers.ImageServerProvider
import qupath.lib.color.ColorDeconvolutionStains
import qupath.lib.objects.PathObjects
import qupath.lib.roi.ROIs
import qupath.lib.regions.ImagePlane
import qupath.imagej.detect.cells.WatershedCellDetection
import java.io.File

def outDir = new File(args[0])
outDir.mkdirs()

def samples = [
    ["HE_M2806", new File(args[1], "HE_M2806_ROI.tiff").getPath(), 0.548645d],
    ["HE_M2800", new File(args[1], "HE_M2800_ROI.tiff").getPath(), 0.548645d]
]
def thresholds = [0.4d, 0.25d, 0.15d, 0.10d]

for (def item : samples) {
    def sid = item[0]
    def f = new File(item[1])
    def pxUm = item[2]
    for (def th : thresholds) {
        def t0 = System.nanoTime()
        def server = ImageServerProvider.buildServer(f.toURI().toString(), java.awt.image.BufferedImage.class)
        def imageData = new ImageData<>(server, ImageType.BRIGHTFIELD_H_E)
        // Exact stain matrix from MyoPath2_segment.groovy line 49
        def stains = ColorDeconvolutionStains.parseColorDeconvolutionStainsArg(
            '{"Name" : "H&E default", "Stain 1" : "Hematoxylin", "Values 1" : "0.6511078257574492 0.7011930431234068 0.29049426072255424", "Stain 2" : "Eosin", "Values 2" : "0.21589893562087106 0.8011960501132093 0.5580972485873467", "Background" : " 255 255 255"}'
        )
        imageData.setColorDeconvolutionStains(stains)

        def w = server.getWidth()
        def h = server.getHeight()
        def roi = ROIs.createRectangleROI(0, 0, w, h, ImagePlane.getDefaultPlane())
        def ann = PathObjects.createAnnotationObject(roi)
        imageData.getHierarchy().addObject(ann)
        imageData.getHierarchy().getSelectionModel().setSelectedObject(ann)

        // Convert exact MyoPath2_segment.groovy micron parameters to exact pixels at pxUm = 0.548645 um/px
        // (matching server pixelCalibration even if TIFF lacks embedded micron tags)
        def bgPx = 8.0d / pxUm
        def sigPx = 1.5d / pxUm
        def minAPx = 10.0d / (pxUm * pxUm)
        def maxAPx = 500.0d / (pxUm * pxUm)

        def plugin = new WatershedCellDetection()
        def params = String.format(
            '{"detectionImageBrightfield":"Hematoxylin OD","backgroundRadius":%.4f,"medianRadius":0.0,"sigma":%.4f,"minArea":%.4f,"maxArea":%.4f,"threshold":%.3f,"maxBackground":2.0,"watershedPostProcess":true,"cellExpansion":0.0,"includeNuclei":true,"smoothBoundaries":true,"makeMeasurements":false}',
            bgPx, sigPx, minAPx, maxAPx, th
        )
        def runner = qupath.lib.plugins.TaskRunnerUtils.getDefaultInstance().createTaskRunner(1)
        plugin.runPlugin(runner, imageData, params)
        def detections = imageData.getHierarchy().getDetectionObjects()
        def dt = (System.nanoTime() - t0) / 1e9

        // Save centroids CSV + 16-bit label mask
        def tag = String.format("%s_qupath_th%03d", sid, (int)Math.round(th * 100))
        def sb = new StringBuilder("id,cx,cy,area_px\n")
        def maskImg = new java.awt.image.BufferedImage(w, h, java.awt.image.BufferedImage.TYPE_USHORT_GRAY)
        def raster = maskImg.getRaster()
        int idx = 1
        for (def det : detections) {
            def nRoi = det.getROI()
            sb.append(String.format("%d,%.3f,%.3f,%.2f\n", idx, nRoi.getCentroidX(), nRoi.getCentroidY(), nRoi.getArea()))
            if (th == 0.4d || th == 0.15d) {
                def shape = nRoi.getShape()
                def bounds = shape.getBounds()
                int x0 = Math.max(0, bounds.x)
                int y0 = Math.max(0, bounds.y)
                int x1 = Math.min(w - 1, bounds.x + bounds.width)
                int y1 = Math.min(h - 1, bounds.y + bounds.height)
                for (int y = y0; y <= y1; y++) {
                    for (int x = x0; x <= x1; x++) {
                        if (shape.contains(x + 0.5d, y + 0.5d)) {
                            raster.setSample(x, y, 0, Math.min(idx, 65535))
                        }
                    }
                }
            }
            idx++
        }
        new File(outDir, tag + "_centroids.csv").text = sb.toString()
        if (th == 0.4d || th == 0.15d) {
            javax.imageio.ImageIO.write(maskImg, "PNG", new File(outDir, tag + "_mask.png"))
        }
        println(String.format("REAL QuPath 0.7.1 %s (th=%.2f): %d nuclei in %.2fs", sid, th, detections.size(), dt))
        server.close()
    }
}
