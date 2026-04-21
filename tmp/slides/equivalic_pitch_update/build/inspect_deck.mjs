import { FileBlob, PresentationFile } from "@oai/artifact-tool";

const inputPath = "C:\\Users\\esdep\\Downloads\\equivalic_pitch.pptx";

const blob = await FileBlob.load(inputPath);
const presentation = await PresentationFile.importPptx(blob);

console.log("slides", presentation.slides.count);

presentation.slides.items.forEach((slide, slideIdx) => {
  console.log(`slide ${slideIdx + 1} keys`, Object.keys(slide));
  console.log(`slide ${slideIdx + 1} shapeCount`, slide.shapes?.items?.length ?? slide.shapes?.count ?? "na");
  if (slide.shapes?.items) {
    slide.shapes.items.forEach((shape, shapeIdx) => {
      const keys = Object.keys(shape);
      const textValue = shape.text?.value ?? shape.text?.toString?.() ?? "";
      if (textValue) {
        console.log(`slide ${slideIdx + 1} shape ${shapeIdx + 1}`, keys, JSON.stringify(textValue));
        if (slideIdx === 0 && shapeIdx === 4) {
          console.log("shape data sample", JSON.stringify(shape.data).slice(0, 1200));
        }
      }
    });
  }
});
